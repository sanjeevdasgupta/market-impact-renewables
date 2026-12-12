"""Download GB nuclear outage messages (Elexon REMIT), 2020 to 2025.

1. List the latest revision of every nuclear unavailability message
   whose event overlaps the period.
2. Fetch each message's details (one call per message) and save headers
   and outage profiles as two CSVs.

Run from the repo root:

    uv run python -m data_pipeline.download_elexon_remit

Notes:
1. GB nuclear outages come from Elexon for the whole period (not ENTSO-E
   until June 2021), so there is no break between sources. GB generators
   publish their REMIT messages on Elexon's platform.
2. latestRevisionOnly=true gives the final version of each message, as
   for the other zones.
3. All event statuses are kept (e.g. "Dismissed" = withdrawn by the
   operator); which to use is decided when the series is built.
4. The list is queried week to week; a message overlapping several
   months appears more than once and is kept once.
5. Details are cached in a JSON lines file, so an interrupted run
   resumes where it stopped.
"""

import argparse
import json
import time

import pandas as pd
import requests

from zone_settings import ROOT

BASE_URL = "https://data.elexon.co.uk/bmrs/api/v1/remit"
OUT_DIR = ROOT / "data" / "raw" / "elexon"
CACHE = OUT_DIR / "remit_nuclear_details.jsonl"
# One day of margin.
START, END = pd.Timestamp("2019-12-31", tz="UTC"), pd.Timestamp("2026-01-02", tz="UTC")
HEADER_COLS = [
    "id",
    "mrid",
    "revisionNumber",
    "publishTime",
    "eventStatus",
    "unavailabilityType",
    "eventType",
    "assetId",
    "affectedUnit",
    "normalCapacity",
    "availableCapacity",
    "unavailableCapacity",
    "eventStartTime",
    "eventEndTime",
    "cause",
]
CHUNK = pd.Timedelta(days=7)  # a one-week window works; one month is refused (400)


def get_json(url, params=None, retries=3):
    """Return the data of one API call, with retries."""
    for attempt in range(retries):
        try:
            r = requests.get(url, params=params, timeout=60)
            # Request is wrong: retrying won't help, show Elexon's
            # message.
            if 400 <= r.status_code < 500:
                raise ValueError(f"{r.status_code} for {r.url}: {r.text[:500]}")
            r.raise_for_status()
            return r.json()["data"]
        except requests.RequestException as err:
            print(f"  retry {attempt + 1} for {url}: {err}")
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"failed after {retries} attempts: {url} {params}")


def list_ids():
    """Step 1: list the message IDs, week by week."""
    ids = set()
    start = START
    while start < END:
        end = min(start + CHUNK, END)
        params = {
            "from": start.strftime("%Y-%m-%dT%H:%MZ"),
            "to": end.strftime("%Y-%m-%dT%H:%MZ"),
            "messageType": "UnavailabilitiesOfElectricityFacilities",
            "fuelType": "Nuclear",
            "latestRevisionOnly": "true",
            "format": "json",
        }
        rows = get_json(f"{BASE_URL}/list/by-event", params)
        ids |= {r["id"] for r in rows}
        print(f"  {start:%Y-%m-%d}: {len(rows)} messages, {len(ids)} unique so far", flush=True)
        start = end
        time.sleep(0.3)
    return sorted(ids)


def fetch_details(ids):
    """Step 2: fetch the details of each message.

    Cached, so a rerun only fetches what is missing.
    """
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    done = set()
    if CACHE.exists():
        with open(CACHE) as f:
            done = {json.loads(line)["id"] for line in f}
    todo = [i for i in ids if i not in done]
    print(f"{len(done)} messages cached, {len(todo)} to fetch")
    with open(CACHE, "a") as f:
        for n, msg_id in enumerate(todo, 1):
            for msg in get_json(f"{BASE_URL}/{msg_id}", {"format": "json"}):
                f.write(json.dumps(msg) + "\n")
            if n % 100 == 0:
                print(f"  {n} of {len(todo)}", flush=True)
            time.sleep(0.2)


def write_csvs(ids):
    """Save headers and outage profiles as two CSVs.

    Headers have one row per message, profiles one row per profile
    segment.
    """
    with open(CACHE) as f:
        msgs = [m for m in map(json.loads, f) if m["id"] in set(ids)]
    headers = pd.DataFrame(msgs).reindex(columns=HEADER_COLS)
    profiles = pd.DataFrame(
        [{"id": m["id"], **p} for m in msgs for p in (m.get("outageProfile") or [])]
    )
    headers.to_csv(OUT_DIR / "remit_nuclear_messages.csv", index=False)
    profiles.to_csv(OUT_DIR / "remit_nuclear_profiles.csv", index=False)
    print(f"{len(headers)} messages, {len(profiles)} profile segments")
    print(headers["eventStatus"].value_counts().to_string())
    print(f"messages without a profile: {(~headers['id'].isin(profiles['id'])).sum()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.parse_args()
    ids = list_ids()
    fetch_details(ids)
    write_csvs(ids)
