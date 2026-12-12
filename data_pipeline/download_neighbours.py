"""Download ENTSO-E forecasts for neighbours that are not study zones.

Day-ahead load and wind/solar forecasts, saved to
data/raw/entsoe/{code}/ in the same layout as the study zones, so
read_series works unchanged. Study zones already have these files; GB as
a neighbour uses our own GB series.

Run from the repo root:

    uv run python -m data_pipeline.download_neighbours
"""

import argparse
import os

import pandas as pd
from dotenv import load_dotenv
from entsoe.entsoe import EntsoePandasClient
from entsoe.exceptions import NoMatchingDataError

from data_pipeline.download_entsoe import RAW_DIR, SERIES
from zone_settings import ROOT, get_zone, list_zones

NEIGHBOUR_SERIES = ["load_forecast", "wind_solar_forecast"]
YEARS = range(2020, 2026)
MARGIN = pd.Timedelta(days=1)  # extra day at both ends so every study zone's local year is covered


def neighbours_to_download():
    """Return the neighbours in zones.yaml that are not study zones."""
    study = set(list_zones())
    listed = set()
    for code in study:
        listed |= set(get_zone(code)["neighbours"])
    return sorted(listed - study)


def utc_window(year):
    """Return the download window of one calendar year in UTC.

    With a margin at the start of the first and the end of the last
    year.
    """
    start = pd.Timestamp(f"{year}-01-01", tz="UTC")
    end = pd.Timestamp(f"{year + 1}-01-01", tz="UTC")
    if year == YEARS[0]:
        start -= MARGIN
    if year == YEARS[-1]:
        end += MARGIN
    return start, end


def download_neighbours(codes=None, force=False):
    """Download the forecasts of all neighbours."""
    load_dotenv(ROOT / ".env")
    client = EntsoePandasClient(
        api_key=os.getenv("ENTSOE_API_KEY"), timeout=60, retry_count=3, retry_delay=10
    )
    log = []
    for code in codes or neighbours_to_download():
        out_dir = RAW_DIR / code
        out_dir.mkdir(parents=True, exist_ok=True)
        for series in NEIGHBOUR_SERIES:
            for year in YEARS:
                path = out_dir / f"{series}_{year}.csv"
                if path.exists() and not force:
                    log.append((code, series, year, "skipped (exists)", None))
                    continue
                start, end = utc_window(year)
                try:
                    data = SERIES[series](client, code, start, end)
                    data = data[data.index < end]
                    if isinstance(data, pd.Series):
                        data = data.to_frame(name=series)
                    data.to_csv(path)
                    log.append((code, series, year, "ok", len(data)))
                except NoMatchingDataError:
                    # Expected for wind/solar in AT, CH, CZ, SK, LT, EE.
                    log.append((code, series, year, "no data", 0))
                except Exception as err:
                    log.append((code, series, year, f"error: {err}", None))
                print(code, series, year, log[-1][3], flush=True)
    log_df = pd.DataFrame(log, columns=["zone", "series", "year", "status", "rows"])
    log_df.to_csv(RAW_DIR / "neighbours_download_log.csv", index=False)
    return log_df


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--zones", nargs="*", help="default: all non-study neighbours in zones.yaml"
    )
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    log = download_neighbours(args.zones, args.force)
    print(log.groupby(["series", "status"]).size().to_string())
