"""Download Elexon day-ahead wind and solar forecasts for GB.

The BMRS DGWS series.

One file per year, in the same layout as the ENTSO-E wind_solar_forecast
files.

Run from the repo root:

    uv run python -m data_pipeline.download_elexon_dgws
"""

import argparse
import io
import time

import pandas as pd
import requests

from zone_settings import ROOT, get_zone

BASE_URL = "https://data.elexon.co.uk/bmrs/api/v1/forecast/generation/wind-and-solar/day-ahead"
# Same folder structure as ENTSO-E zones so read_series works unchanged
# (source: Elexon).
OUT_DIR = ROOT / "data" / "raw" / "entsoe" / "GB"
CHUNK_DAYS = 7  # API limit per request
PSR_TYPES = ["Solar", "Wind Offshore", "Wind Onshore"]


def fetch_chunk(start, end, retries=3):
    """Make one API call.

    'from' and 'to' are both inclusive, so neighbouring chunks overlap
    by one row (removed later).
    """
    params = {
        "from": start.strftime("%Y-%m-%d"),
        "to": end.strftime("%Y-%m-%d"),
        "processType": "day ahead",
        "format": "csv",
    }
    for attempt in range(retries):
        try:
            r = requests.get(BASE_URL, params=params, timeout=60)
            r.raise_for_status()
            if not r.text.strip():
                return pd.DataFrame()
            return pd.read_csv(io.StringIO(r.text))
        except requests.RequestException as err:
            print(f"  retry {attempt + 1} for {params['from']}: {err}")
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"failed after {retries} attempts: {params['from']} to {params['to']}")


def to_wide(raw):
    """Turn the long format into one column per type, UTC index.

    The long format has one row per type and half hour.
    """
    raw = raw.copy()
    raw["StartTime"] = pd.to_datetime(raw["StartTime"], utc=True)
    # Overlap rows and any republications.
    raw = raw.sort_values("PublishTime").drop_duplicates(["StartTime", "PsrType"], keep="last")
    wide = raw.pivot(index="StartTime", columns="PsrType", values="Quantity")
    wide.index.name = None
    return wide.reindex(columns=PSR_TYPES).sort_index()


def download_year(year, tz, force=False):
    """Download and save one year.

    Years are in local time, as in the ENTSO-E year files.
    """
    path = OUT_DIR / f"wind_solar_forecast_{year}.csv"
    if path.exists() and not force:
        print(year, "skipped (exists)")
        return
    year_start = pd.Timestamp(f"{year}-01-01", tz=tz)
    year_end = pd.Timestamp(f"{year + 1}-01-01", tz=tz)
    chunks = []
    day = year_start.tz_convert("UTC").normalize() - pd.Timedelta(days=1)  # one day of margin
    last = year_end.tz_convert("UTC").normalize()
    while day < last:
        chunk_end = min(day + pd.Timedelta(days=CHUNK_DAYS), last)
        # Show progress.
        print(f"  {year}: {day.date()} to {chunk_end.date()}", flush=True)
        chunks.append(fetch_chunk(day, chunk_end))
        day = chunk_end
        time.sleep(0.5)
    wide = to_wide(pd.concat(chunks, ignore_index=True))
    wide = wide[(wide.index >= year_start) & (wide.index < year_end)]  # keep this local year only
    # Report coverage: 2 half hours per hour, clock changes handled by
    # the UTC index.
    expected = pd.date_range(year_start, year_end, freq="30min", inclusive="left").tz_convert(
        "UTC"
    )
    missing = expected.difference(wide.index)
    print(
        f"{year}: {len(wide)} rows, {len(missing)} half hours missing, "
        f"NaN per column: {wide.isna().sum().to_dict()}"
    )
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    wide.to_csv(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--years", nargs="*", type=int, default=list(range(2020, 2026)))
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    tz = get_zone("GB")["timezone"]
    for y in args.years:
        download_year(y, tz, args.force)
