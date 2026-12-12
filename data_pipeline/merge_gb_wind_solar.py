"""Combine the GB wind and solar forecasts for 2020 and 2021.

Two copies of the same series: ENTSO-E (published there until 14 June
2021) and Elexon (whose stored history misses some days). Both match
exactly where they overlap, so ENTSO-E is used where it exists and
Elexon fills the rest. Raw files stay as
entsoe_wind_solar_forecast_YYYY.csv and
elexon_wind_solar_forecast_YYYY.csv; the combined file is written as
wind_solar_forecast_YYYY.csv (the name read_series picks up).

Run from the repo root:

    uv run python -m data_pipeline.merge_gb_wind_solar
"""

import pandas as pd

from zone_settings import ROOT

GB_DIR = ROOT / "data" / "raw" / "entsoe" / "GB"
YEARS = [2020, 2021]


def read_raw(path):
    """Read one raw forecast file with a UTC index."""
    df = pd.read_csv(path, index_col=0)
    df.index = pd.to_datetime(df.index, utc=True)
    return df


def merge_year(year):
    """Merge the ENTSO-E and Elexon copies of one year and save them."""
    entsoe = read_raw(GB_DIR / f"entsoe_wind_solar_forecast_{year}.csv")
    elexon = read_raw(GB_DIR / f"elexon_wind_solar_forecast_{year}.csv")
    both = entsoe.index.intersection(elexon.index)
    max_diff = (entsoe.loc[both] - elexon.loc[both, entsoe.columns]).abs().max().max()
    if max_diff > 0.01:  # stop if the two copies ever disagree
        raise ValueError(
            f"{year}: ENTSO-E and Elexon differ by up to {max_diff} MW where both exist"
        )
    merged = entsoe.combine_first(elexon)[entsoe.columns].sort_index()
    print(
        f"{year}: ENTSO-E {len(entsoe)}, Elexon {len(elexon)}, overlap {len(both)}, "
        f"merged {len(merged)} rows (added from Elexon: {len(merged) - len(entsoe)})"
    )
    merged.to_csv(GB_DIR / f"wind_solar_forecast_{year}.csv")


if __name__ == "__main__":
    for y in YEARS:
        merge_year(y)
