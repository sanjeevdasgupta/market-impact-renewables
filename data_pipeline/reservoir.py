"""Weekly hydro reservoir filling (MWh) per zone, mapped to hours.

Lagged one week and mapped onto a zone's hours.

Run from the repo root:

    uv run python -m data_pipeline.reservoir --zone FI

Choices documented here:
1. ES and FR use their own reservoirs. FI and DK_1 use the Nordic total
   (FI + NO_1-NO_5 + SE_1-SE_4), because the Nordic market shares one
   hydro system; DK_1 has no reservoirs of its own.
2. ENTSO-E stamps each week at its start, Monday 00:00 Central European
   time (FR writes summer weeks as 22:00 UTC, the others always 23:00
   UTC). Weeks are matched by their Monday date so all zones line up.
3. Missing weeks (FR: weeks of 9 and 16 May 2022; SE: week of 28 Dec
   2020) are filled by carrying the last available week forward, so no
   later information is used.
4. Every hour gets the value of the week before its own week (one week
   lag), so the control is set before the day-ahead forecasts for that
   hour.
"""

import argparse

import pandas as pd

from data_pipeline import schema
from data_pipeline.clean import RAW_DIR, hourly_index
from zone_settings import get_zone

YEARS = range(2019, 2026)
NORDIC = ["FI", "NO_1", "NO_2", "NO_3", "NO_4", "NO_5", "SE_1", "SE_2", "SE_3", "SE_4"]
RESERVOIR_AREAS = {"ES": ["ES"], "FR": ["FR"], "FI": NORDIC, "DK_1": NORDIC}
LAG = pd.Timedelta(weeks=1)


def read_area(code):
    """Return the weekly reservoir filling of one bidding zone.

    Indexed by the week's Monday date, gaps carried forward.
    """
    s = pd.concat(
        pd.read_csv(RAW_DIR / code / f"reservoir_{y}.csv", index_col=0, parse_dates=True).iloc[
            :, 0
        ]
        for y in YEARS
    )
    # 22:00/23:00 UTC Sunday -> Monday.
    s.index = (s.index + pd.Timedelta(hours=2)).tz_localize(None).normalize()
    if (s.index.dayofweek != 0).any():
        raise ValueError(f"{code}: reservoir weeks not starting on a Monday")
    s = s[~s.index.duplicated()].sort_index()  # year files overlap by the margin days
    weeks = pd.date_range(s.index.min(), s.index.max(), freq="W-MON")
    missing = weeks.difference(s.index)
    if len(missing):
        print(
            f"{code}: {len(missing)} missing weeks carried forward: {[d.date() for d in missing]}"
        )
    return s.reindex(weeks).ffill()


def weekly_reservoir(code):
    """Return the weekly total for a study zone."""
    areas = pd.concat({a: read_area(a) for a in RESERVOIR_AREAS[code]}, axis=1)
    if areas.isna().any().any():
        raise ValueError(f"{code}: reservoir areas do not cover the same weeks")
    return areas.sum(axis=1)


def reservoir_for_zone(code, index):
    """Map the weekly filling onto a zone's hours.

    Every hour gets the value of the week before its own (local) week.
    """
    tz = get_zone(code)["timezone"]
    weekly = weekly_reservoir(code)
    local = index.tz_convert(tz).tz_localize(None).normalize()
    week_start = local - pd.to_timedelta(local.dayofweek, unit="D")
    values = weekly.reindex(week_start - LAG)
    if values.isna().any():
        raise ValueError(
            f"{code}: no reservoir value for weeks before {week_start[values.isna()].min().date()}"
        )
    return pd.Series(values.values, index=index, name=schema.HYDRO_RESERVOIR)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--zone", required=True, choices=list(RESERVOIR_AREAS))
    args = parser.parse_args()
    index = hourly_index(get_zone(args.zone))
    index = index[index >= pd.Timestamp("2020-01-01", tz=get_zone(args.zone)["timezone"])]
    out = reservoir_for_zone(args.zone, index)
    print((out.resample("MS").mean() / 1e6).round(1).to_string())  # monthly mean, TWh
