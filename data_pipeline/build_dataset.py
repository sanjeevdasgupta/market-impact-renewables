"""Build the final hourly dataset for one zone.

Saves it to data/processed/{zone}.csv: the core columns, the controls
built for every zone, the zone's own controls and diagnostics, from
2020 on.

Run from the repo root:

    uv run python -m data_pipeline.build_dataset --zone DE_LU
"""

import argparse

import pandas as pd

from data_pipeline import schema
from data_pipeline.battery import battery_for_zone
from data_pipeline.clean import clean_zone, missing_report
from data_pipeline.features import add_features, holiday_flag, ramps
from data_pipeline.load_external import daily_series, external_for_zone, to_hours
from data_pipeline.neighbours import neighbours_for_zone
from data_pipeline.nuclear import nuclear_for_zone
from data_pipeline.reservoir import reservoir_for_zone
from zone_settings import ROOT, get_zone

PROCESSED_DIR = ROOT / "data" / "processed"
# Neighbour forecasts and several controls start here (local date).
START = "2020-01-01"


def check_index(df, code):
    """Check the index is sorted, with no duplicate or missing hours."""
    idx = df.index
    if idx.has_duplicates:
        raise ValueError(f"{code}: {idx.duplicated().sum()} " "duplicate timestamps")
    if not idx.is_monotonic_increasing:
        raise ValueError(f"{code}: timestamps are not sorted")
    steps = idx.to_series().diff().dropna().unique()
    if len(steps) != 1 or steps[0] != pd.Timedelta(hours=1):
        raise ValueError(f"{code}: timestamps not exactly one hour apart: " f"{steps}")


def extra_control(name, code, index, tz):
    """Build one zone-specific control (listed in extra_controls)."""
    if name == schema.COAL_PRICE:
        return to_hours(daily_series("coal_api2"), index, tz, schema.COAL_PRICE)
    if name == schema.BATTERY_CAPACITY:
        return battery_for_zone(code, index)
    if name == schema.NUCLEAR_AVAILABLE:
        return nuclear_for_zone(code, index)
    if name == schema.HYDRO_RESERVOIR:
        return reservoir_for_zone(code, index)
    raise ValueError(f"{code}: no builder for extra control {name!r}")


def add_controls(df, code, extras, tz):
    """Add holiday, ramps, neighbour residual load and own controls.

    Keeps only hours from START on.
    """
    # Ramps on the full index, so the first hour of 2020 still has a
    # previous hour.
    ramp = ramps(df)
    df = df[df.index >= pd.Timestamp(START, tz=tz)]
    parts = [
        df,
        holiday_flag(df.index, code, tz),
        ramp.reindex(df.index),
        neighbours_for_zone(code, df.index),
    ]
    parts += [extra_control(name, code, df.index, tz) for name in extras]
    return pd.concat(parts, axis=1)


def build_zone(code, rebuild_external=False):
    """Build the combined, cleaned hourly dataset for one zone."""
    zone = get_zone(code)
    extras = zone["extra_controls"]

    # Combine all parts on the same hourly UTC index.
    entsoe = clean_zone(code)
    external = external_for_zone(code, rebuild_external)
    if not entsoe.index.equals(external.index):
        raise ValueError(f"{code}: ENTSO-E and external data have " "different time indices")
    df = add_features(pd.concat([entsoe, external], axis=1), code)
    df = add_controls(df, code, extras, zone["timezone"])
    check_index(df, code)

    # Drop hours where a required input is missing.
    required = schema.required_cols(extras)
    incomplete = df[required].isna().any(axis=1)
    print("Missing values before dropping (per local year):")
    print(missing_report(df[required], zone["timezone"]).to_string())
    print(f"Dropping {incomplete.sum()} of {len(df)} hours " f"({incomplete.mean():.2%})")
    df = df[~incomplete]

    # Check the columns use the standard names and order and that
    # nothing is missing.
    df = df[schema.dataset_cols(extras)]
    schema.check_columns(df, extras)
    missing = df.isna().sum()
    if missing.any():
        raise ValueError(
            f"{code}: missing values left after dropping: " f"{missing[missing > 0].to_dict()}"
        )
    df.index.name = schema.TIMESTAMP
    return df


def save_zone(df, code):
    """Save a zone's dataset to data/processed/{zone}.csv."""
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    path = PROCESSED_DIR / f"{code}.csv"
    df.to_csv(path)
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--zone", required=True)
    parser.add_argument(
        "--rebuild-external",
        action="store_true",
        help="rebuild gas/carbon daily files from sources",
    )
    args = parser.parse_args()
    df = build_zone(args.zone, args.rebuild_external)
    path = save_zone(df, args.zone)
    print(f"Saved {len(df)} hours x {df.shape[1]} columns to " f"{path.relative_to(ROOT)}")
    print(f"From {df.index.min()} to {df.index.max()} (UTC)")
