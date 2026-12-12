"""Extract one embedded wind and solar forecast per half hour from NESO.

From the NESO embedded archives: the latest forecast run at or before
09:00 UTC on the day before delivery (NESO's national demand forecast is
published around 08:45-09:45 UTC on the day before).

Run from the repo root:

    uv run python -m data_pipeline.extract_neso_embedded
"""

import pandas as pd

from data_pipeline.gb_sources import EMBEDDED_FILE, settlement_to_utc
from zone_settings import ROOT

ARCHIVE_DIR = ROOT / "data" / "external" / "source" / "neso"
CUTOFF = pd.Timedelta(hours=9)  # run must be at or before 09:00 UTC on the day before
COLS = [
    "SETTLEMENT_DATE",
    "SETTLEMENT_PERIOD",
    "EMBEDDED_WIND_FORECAST",
    "EMBEDDED_SOLAR_FORECAST",
    "Forecast_Datetime",
]


def best_in_chunk(chunk):
    """Keep the latest eligible run per half hour within one chunk."""
    date = pd.to_datetime(chunk["SETTLEMENT_DATE"].str[:10])
    run = pd.to_datetime(chunk["Forecast_Datetime"], utc=True)
    cutoff = (date - pd.Timedelta(days=1)).dt.tz_localize("UTC") + CUTOFF
    chunk = chunk[run <= cutoff].assign(run=run[run <= cutoff])
    return chunk.sort_values("run").drop_duplicates(
        ["SETTLEMENT_DATE", "SETTLEMENT_PERIOD"], keep="last"
    )


def extract():
    """Extract one forecast per half hour from all archives; save it."""
    candidates = []
    for path in sorted(ARCHIVE_DIR.glob("embedded_archive_*.csv")):
        print("reading", path.name)
        for chunk in pd.read_csv(path, usecols=COLS, chunksize=2_000_000):
            candidates.append(best_in_chunk(chunk))
    # Runs for early January can sit in the previous year's archive, so
    # pick the latest across all files.
    best = (
        pd.concat(candidates)
        .sort_values("run")
        .drop_duplicates(["SETTLEMENT_DATE", "SETTLEMENT_PERIOD"], keep="last")
    )
    best.index = settlement_to_utc(best["SETTLEMENT_DATE"], best["SETTLEMENT_PERIOD"])
    out = best.rename(
        columns={
            "EMBEDDED_WIND_FORECAST": "embedded_wind",
            "EMBEDDED_SOLAR_FORECAST": "embedded_solar",
        }
    )[["embedded_wind", "embedded_solar", "run"]]
    out = out.sort_index()
    out.index.name = "timestamp_utc"
    lead = (out.index - out["run"]).dt.total_seconds() / 3600
    print(
        f"{len(out)} half hours, {out.index.min()} to {out.index.max()}, "
        "lead time hours min/median/max: "
        f"{lead.min():.1f} / {lead.median():.1f} / {lead.max():.1f}"
    )
    EMBEDDED_FILE.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(EMBEDDED_FILE)


if __name__ == "__main__":
    extract()
