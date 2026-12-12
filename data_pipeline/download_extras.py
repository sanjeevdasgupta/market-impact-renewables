"""Download ENTSO-E data for the zone-specific controls.

One file per series per year, saved to data/raw/entsoe/{code}/ in the
same layout as the other series:

- nuclear_outages: unavailability of generation units (all outage
  messages), nuclear units only;
- reservoir: weekly filling of hydro reservoirs (MWh), per bidding zone.

Run from the repo root:

    uv run python -m data_pipeline.download_extras

Notes:
1. ENTSO-E outage queries cannot be filtered by production type, so all
   outages of the zone are downloaded and only rows with plant_type
   "Nuclear" are saved. Every message version is kept (mrid + revision);
   choosing the final version per message happens when the series is
   built.
2. An outage is returned for every window it overlaps, so long outages
   appear in more than one year file.
3. GB is not included: ENTSO-E has no GB data after 15 June 2021, so GB
   nuclear needs a separate source.
4. Reservoir filling is published per bidding zone (NO_1-NO_5,
   SE_1-SE_4, FI, ES, FR), not per country. 2019 is included so the
   first weeks of 2020 can use the previous week's value.
"""

import argparse
import os

import pandas as pd
from dotenv import load_dotenv
from entsoe.entsoe import EntsoePandasClient
from entsoe.exceptions import NoMatchingDataError

from data_pipeline.download_entsoe import RAW_DIR
from zone_settings import ROOT

NUCLEAR_ZONES = ["DE_LU", "FR", "ES", "FI"]
RESERVOIR_ZONES = [
    "ES",
    "FI",
    "FR",
    "NO_1",
    "NO_2",
    "NO_3",
    "NO_4",
    "NO_5",
    "SE_1",
    "SE_2",
    "SE_3",
    "SE_4",
]
YEARS = {"nuclear_outages": range(2020, 2026), "reservoir": range(2019, 2026)}
MARGIN = pd.Timedelta(days=1)  # extra day at both ends so every local year is covered


def nuclear_outages(client, code, start, end):
    """Return outage messages of nuclear units only.

    The index (message creation time) becomes a normal column.
    """
    df = client.query_unavailability_of_generation_units(code, start=start, end=end)
    return df[df["plant_type"] == "Nuclear"].reset_index()


def reservoir(client, code, start, end):
    """Return weekly hydro reservoir filling for one zone."""
    return client.query_aggregate_water_reservoirs_and_hydro_storage(code, start=start, end=end)


SERIES = {
    "nuclear_outages": (nuclear_outages, NUCLEAR_ZONES),
    "reservoir": (reservoir, RESERVOIR_ZONES),
}


def utc_window(year, years):
    """Return the download window of one calendar year in UTC.

    With a margin at the start of the first and the end of the last
    year.
    """
    start = pd.Timestamp(f"{year}-01-01", tz="UTC")
    end = pd.Timestamp(f"{year + 1}-01-01", tz="UTC")
    if year == years[0]:
        start -= MARGIN
    if year == years[-1]:
        end += MARGIN
    return start, end


def download_extras(series_list=None, codes=None, force=False):
    """Download the series for the zone-specific controls."""
    load_dotenv(ROOT / ".env")
    client = EntsoePandasClient(
        api_key=os.getenv("ENTSOE_API_KEY"), timeout=60, retry_count=3, retry_delay=10
    )
    log = []
    for series in series_list or SERIES:
        func, zones = SERIES[series]
        years = YEARS[series]
        for code in codes or zones:
            out_dir = RAW_DIR / code
            out_dir.mkdir(parents=True, exist_ok=True)
            for year in years:
                path = out_dir / f"{series}_{year}.csv"
                if path.exists() and not force:
                    log.append((code, series, year, "skipped (exists)", None))
                    continue
                start, end = utc_window(year, years)
                try:
                    data = func(client, code, start, end)
                    if isinstance(data, pd.Series):
                        data = data.to_frame(name=series)
                    data.to_csv(path, index=series != "nuclear_outages")
                    log.append((code, series, year, "ok", len(data)))
                except NoMatchingDataError:
                    # Expected for DE_LU nuclear after April 2023.
                    log.append((code, series, year, "no data", 0))
                except Exception as err:  # for network errors
                    log.append((code, series, year, f"error: {err}", None))
                print(code, series, year, log[-1][3], log[-1][4])
    log_df = pd.DataFrame(log, columns=["zone", "series", "year", "status", "rows"])
    log_df.to_csv(RAW_DIR / "extras_download_log.csv", index=False)
    return log_df


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--series", nargs="*", choices=list(SERIES))
    parser.add_argument("--zones", nargs="*")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    print(download_extras(args.series, args.zones, args.force))
