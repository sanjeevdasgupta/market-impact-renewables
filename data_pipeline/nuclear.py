"""Available nuclear capacity (MW) per zone and hour.

Capacity of operating units minus unavailable MW from outage messages.

Run from the repo root:

    uv run python -m data_pipeline.nuclear --zone FR

Choices documented here:
1. Sources: ENTSO-E outage messages for DE_LU, FR, ES and FI; Elexon
   REMIT messages for GB (whole period).
2. Only the final state of each message is used: ENTSO-E messages marked
   "Cancelled" are dropped and the highest revision per message is kept;
   for GB only "Active" messages are kept ("Dismissed" ones describe
   outages that did not happen as announced: with them, available
   capacity falls below actual GB nuclear generation in most months).
3. Unit capacity = the capacity stated in the unit's outage messages
   (taken from all messages, as some units have only cancelled/dismissed
   ones), so capacity and unavailable MW come from the same source (FR:
   sums to IAEA's 63,130 MW in Jan 2020 and 61,370 MW after Fessenheim).
   Loviisa (FI) is reported per generator (248 MW of about 507 MW per
   reactor), a constant offset that does not affect the estimates.
4. Openings and closures come from
   data/external/source/nuclear/reactor_changes.csv: a new unit counts
   from its grid connection date, a closing unit up to and including its
   shutdown date (local time). Outage messages outside these dates are
   ignored (e.g. GB closures published as outages until 2050, Fessenheim
   until 2099, Olkiluoto 3 messages before its grid connection).
5. A unit can have several overlapping messages (and ENTSO-E repeats
   some outages under several documents), so each unit counts once per
   minute with its largest unavailable MW; hourly values are averages
   over the hour.
6. Known gaps: Loviisa's outages are mostly not published on ENTSO-E; GB
   "Active" messages leave available capacity on average about 950 MW
   above actual generation (unreported de-ratings).
7. Data quirks: GB messages for T_WBURB-41/43 (West Burton B, a gas
   plant) carry fuel type "Nuclear" and are dropped; GB asset "DNGB22"
   without the T_ prefix duplicates T_DNGB22 (all its messages are
   Dismissed anyway).
"""

import argparse
import json

import numpy as np
import pandas as pd

from data_pipeline import schema
from data_pipeline.clean import RAW_DIR, hourly_index
from zone_settings import ROOT, get_zone

ELEXON_CACHE = ROOT / "data" / "raw" / "elexon" / "remit_nuclear_details.jsonl"
CHANGES_FILE = ROOT / "data" / "external" / "source" / "nuclear" / "reactor_changes.csv"
GB_DROP = ("T_WBURB",)  # gas plant units mislabelled as nuclear
STEP = pd.Timedelta(minutes=1)  # resolution of the outage messages


def entsoe_segments(code):
    """Return ENTSO-E availability segments.

    One row per segment with unit, start, end, capacity and available
    MW. Capacity per unit comes from all messages (a unit whose messages
    were all cancelled still exists).
    """
    d = pd.concat(pd.read_csv(f) for f in sorted((RAW_DIR / code).glob("nuclear_outages_*.csv")))
    d = d.drop_duplicates()  # year files overlap
    capacity = d.groupby("production_resource_name")["nominal_power"].max()
    d = d[d["docstatus"] != "Cancelled"]
    d = d[d["revision"] == d.groupby("mrid")["revision"].transform("max")]
    seg = pd.DataFrame(
        {
            "unit": d["production_resource_name"],
            "start": pd.to_datetime(d["start"], utc=True),
            "end": pd.to_datetime(d["end"], utc=True),
            "capacity": d["nominal_power"].astype(float),
            "available": d["avail_qty"].astype(float),
        }
    )
    return seg, capacity.astype(float)


def gb_segments():
    """Return Elexon availability segments (Active messages only).

    The outage profile where given, otherwise the event period with one
    available value. Capacity per unit comes from all messages (T_HEYM11
    has no Active message at all).
    """
    with open(ELEXON_CACHE) as f:
        msgs = {m["id"]: m for m in map(json.loads, f)}.values()  # one entry per message id
    msgs = [
        m for m in msgs if m["assetId"].startswith("T_") and not m["assetId"].startswith(GB_DROP)
    ]
    capacity = pd.DataFrame(msgs).groupby("assetId")["normalCapacity"].max().astype(float)
    rows = []
    for m in msgs:
        if m["eventStatus"] != "Active":
            continue
        profile = m.get("outageProfile") or [
            {
                "startTime": m["eventStartTime"],
                "endTime": m["eventEndTime"],
                "capacity": m["availableCapacity"],
            }
        ]
        rows += [
            {
                "unit": m["assetId"],
                "start": p["startTime"],
                "end": p["endTime"],
                "capacity": float(m["normalCapacity"]),
                "available": float(p["capacity"]),
            }
            for p in profile
        ]
    seg = pd.DataFrame(rows)
    seg["start"] = pd.to_datetime(seg["start"], utc=True)
    seg["end"] = pd.to_datetime(seg["end"], utc=True)
    return seg, capacity


def operating_windows(code, tz):
    """Return the operating window per unit (UTC).

    From reactor_changes.csv; units not listed operate throughout.
    """
    ch = pd.read_csv(CHANGES_FILE)
    ch = ch[ch["zone"] == code]
    first = pd.to_datetime(ch["grid_connection"]).dt.tz_localize(tz)
    # End of shutdown day.
    last = (pd.to_datetime(ch["permanent_shutdown"]) + pd.Timedelta(days=1)).dt.tz_localize(tz)
    return {
        u: (f if pd.notna(f) else None, l if pd.notna(l) else None)
        for u, f, l in zip(ch["outage_unit"], first, last)
    }


def nuclear_for_zone(code, index):
    """Return the hourly available nuclear capacity of a zone."""
    tz = get_zone(code)["timezone"]
    seg, capacity = gb_segments() if code == "GB" else entsoe_segments(code)
    seg["unavailable"] = (seg["capacity"] - seg["available"]).clip(lower=0)
    windows = operating_windows(code, tz)
    unknown = set(windows) - set(capacity.index)
    if unknown:
        raise ValueError(
            f"{code}: units in reactor_changes.csv not found in the outage data: {unknown}"
        )
    grid = pd.date_range(
        index.min(), index.max() + pd.Timedelta(hours=1), freq=STEP, inclusive="left"
    )
    total = np.zeros(len(grid))
    for unit, cap in capacity.items():
        g = seg[seg["unit"] == unit]
        first, last = windows.get(unit, (None, None))
        lo = grid.searchsorted(first) if first is not None else 0
        hi = grid.searchsorted(last) if last is not None else len(grid)
        unav = np.zeros(len(grid))
        for s, e, u in zip(g["start"], g["end"], g["unavailable"]):
            i0, i1 = max(grid.searchsorted(s), lo), min(grid.searchsorted(e), hi)
            if i1 > i0:
                unav[i0:i1] = np.maximum(unav[i0:i1], min(u, cap))
        avail = cap - unav
        avail[:lo] = 0
        avail[hi:] = 0
        total += avail
    hourly = pd.Series(total, index=grid).resample("h").mean().reindex(index)
    return hourly.rename(schema.NUCLEAR_AVAILABLE)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--zone", required=True, choices=["DE_LU", "FR", "ES", "FI", "GB"])
    args = parser.parse_args()
    zone = get_zone(args.zone)
    index = hourly_index(zone)
    index = index[index >= pd.Timestamp("2020-01-01", tz=zone["timezone"])]
    out = nuclear_for_zone(args.zone, index)
    print(out.resample("MS").mean().round(0).to_string())  # monthly mean MW
