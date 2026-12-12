"""Neighbour residual load (MW) for a study zone.

The sum over directly connected neighbours of load forecast minus wind
forecast minus solar forecast (all day-ahead, ENTSO-E; GB from our own
GB series).

Run from the repo root:

    uv run python -m data_pipeline.neighbours --zone FR

Choices documented here:
1. Neighbours = direct links in zones.yaml (neighbours); a link with a
   date counts from that local delivery day (e.g. NordLink, Viking),
   before it the neighbour is left out of the sum.
2. Wind or solar that a neighbour does not publish counts as 0 (e.g. CZ
   wind); a series that starts during the period counts as 0 before its
   first value (e.g. EE solar from 2021, SE_3 solar from late 2021). Its
   load counts. A column that never exceeds NEGLIGIBLE_MW counts as 0
   where missing (NO_2 and NO_4 offshore wind: published only in some
   periods, at most 4.7 MW).
3. Short gaps inside a neighbour's series (at most MAX_GAP_HOURS hours
   in a row) are filled by linear interpolation; hours in longer gaps
   stay missing, so the neighbour sum is missing and the hour is dropped
   later.
4. GB as a neighbour uses the GB load forecast (ENTSO-E, then NESO) and
   wind/solar (ENTSO-E/Elexon) built for GB.
5. The three sums (load, wind, solar) are kept as diagnostic columns;
   only the residual load is a control.
"""

import argparse

import numpy as np
import pandas as pd

from data_pipeline import schema
from data_pipeline.clean import (
    clean_load_forecast,
    clean_wind_solar,
    hourly_index,
    read_series,
    to_hourly,
)
from zone_settings import get_zone

# Longest run of missing hours filled by interpolation (0 = no filling).
MAX_GAP_HOURS = 3
# A published column that never exceeds this (e.g. NO_2/NO_4 offshore
# wind) counts as 0 when missing.
NEGLIGIBLE_MW = 10


def fill_short_gaps(s, max_hours):
    """Fill short runs of missing values by linear interpolation.

    Only runs of at most max_hours, with known values on both sides.
    """
    if max_hours == 0:
        return s
    missing = s.isna()
    run_id = (missing != missing.shift()).cumsum()
    run_len = missing.groupby(run_id).transform("sum")
    filled = s.interpolate(limit_area="inside")
    return s.where(~(missing & (run_len <= max_hours)), filled)


def gap_counts(before, after):
    """Count the hours that are filled and those that stay missing.

    Inside the window only.
    """
    return int((before.isna() & after.notna()).sum()), int(after.isna().sum())


def renewable(raw, columns, index):
    """Return one wind or solar column of a neighbour.

    0 if not published, and 0 before the first published value.
    """
    present = [c for c in columns if c in raw.columns]
    if not present:
        return pd.Series(0.0, index=index)
    parts = []
    for col in present:
        s = raw[col].copy()
        if s.max() < NEGLIGIBLE_MW:  # only (near) zero values published, mostly missing otherwise
            s = s.fillna(0.0)
        first = s.first_valid_index()
        if first is not None:
            s[s.index < first] = 0.0
        parts.append(to_hourly(s.to_frame(), index)[col])
    return sum(parts)


def neighbour_forecasts(code, index):
    """Return one neighbour's forecasts on the study zone's hours.

    Load, wind and solar forecasts.
    """
    if code == "GB":
        gb = get_zone("GB")
        load = clean_load_forecast("GB", index, gb)[schema.LOAD_FORECAST]
        ws = clean_wind_solar("GB", index)
        return pd.DataFrame(
            {"load": load, "wind": ws[schema.WIND_FORECAST], "solar": ws[schema.SOLAR_FORECAST]}
        )
    load = to_hourly(read_series(code, "load_forecast")[["Forecasted Load"]], index)[
        "Forecasted Load"
    ]
    try:
        raw = read_series(code, "wind_solar_forecast")
    except FileNotFoundError:  # no wind/solar file at all for this neighbour
        raw = pd.DataFrame(index=pd.DatetimeIndex([], tz="UTC"))
    return pd.DataFrame(
        {
            "load": load,
            "wind": renewable(raw, ["Wind Onshore", "Wind Offshore"], index),
            "solar": renewable(raw, ["Solar"], index),
        }
    )


def neighbours_for_zone(code, index, max_gap_hours=MAX_GAP_HOURS):
    """Return neighbour sums and residual load for a study zone."""
    zone = get_zone(code)
    local_dates = index.tz_convert(zone["timezone"]).tz_localize(None).normalize()
    total = pd.DataFrame(0.0, index=index, columns=["load", "wind", "solar"])
    report = []
    for nb, opened in zone["neighbours"].items():
        active = (
            np.ones(len(index), dtype=bool)
            if opened is None
            else (local_dates >= pd.Timestamp(opened))
        )
        f = neighbour_forecasts(nb, index)
        row = {"neighbour": nb, "from": opened or "start"}
        for col in f.columns:
            before = f[col].where(active)
            after = fill_short_gaps(before, max_gap_hours)
            row[f"{col}_filled"], row[f"{col}_missing"] = gap_counts(before[active], after[active])
            f[col] = after.where(active, 0.0)  # inactive link -> contributes 0
        total += f  # NaN where any active neighbour is missing
        report.append(row)
    print(pd.DataFrame(report).to_string(index=False))
    return pd.DataFrame(
        {
            schema.NEIGHBOUR_RESIDUAL_LOAD: total["load"] - total["wind"] - total["solar"],
            schema.NEIGHBOUR_LOAD: total["load"],
            schema.NEIGHBOUR_WIND: total["wind"],
            schema.NEIGHBOUR_SOLAR: total["solar"],
        },
        index=index,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--zone", required=True)
    parser.add_argument("--max-gap-hours", type=int, default=MAX_GAP_HOURS)
    args = parser.parse_args()
    zone = get_zone(args.zone)
    index = hourly_index(zone)
    index = index[index >= pd.Timestamp("2020-01-01", tz=zone["timezone"])]
    out = neighbours_for_zone(args.zone, index, args.max_gap_hours)
    print(
        "hours with neighbour residual load missing: "
        f"{out[schema.NEIGHBOUR_RESIDUAL_LOAD].isna().sum()} of {len(out)}"
    )
    print((out.resample("YS").mean() / 1000).round(1).to_string())  # yearly means, GW
