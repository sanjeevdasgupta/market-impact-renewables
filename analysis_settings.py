"""Settings for the analysis scripts (DML and LWPR).

Says which dataset to read, which columns to use and where outputs go.
Choose the zone and model version with environment variables; without
ZONE, everything runs as in the original UK paper:

    uv run python -m double_machine_learning.dml_overall_wind
        -> UK replication (paper data)
    ZONE=DE_LU MODEL=v5 uv run python -m double_machine_learning.dml_overall_wind
        -> Germany-Luxembourg, final model

Optional: N_ITER=5 for a quick test run (default 100 bootstraps per
window).
"""

import os

import numpy as np
import pandas as pd
from scipy.ndimage import gaussian_filter1d

from data_pipeline import schema
from zone_settings import ROOT, get_zone

# Column names in the original UK dataset mapped to standard names in
# schema.py.
UK_COLUMNS = {
    schema.PRICE: "Day Ahead APX Price",
    schema.LOAD_FORECAST: "estimated_load",
    schema.WIND_FORECAST: "wind_forecast",
    schema.SOLAR_FORECAST: "solar_forecast",
    schema.WIND_CAPACITY: "wind_capacity",
    schema.SOLAR_CAPACITY: "solar_capacity",
    schema.GAS_PRICE: "MID_NBP",
    schema.CO2_PRICE: "MID_CO2",
    schema.WIND_PENETRATION: "forecasted_wind_penetration",
    schema.SOLAR_PENETRATION: "forecasted_solar_penetration",
    schema.HOUR: "Hour",
    schema.DAY_OF_WEEK: "Day",
    schema.MONTH: "Month",
    schema.YEAR: "Year",
    schema.DAYLIGHT_HOURS: "Daylight Hours",
}

# Common analysis period for all zones (inclusive dates, zone local
# time).
PERIOD = ("2020-01-01", "2025-12-31")

# Sliding window in hours. The UK paper used 10,000 / 1,000
# observations on half-hourly data, i.e. 5,000 / 500 hours.
WINDOW_SIZE, STEP_SIZE = 5000, 500

# MODEL chooses the version. v1 to v5 form a ladder: each version
# changes one thing relative to the previous one, and all five use the
# same hours, so the steps are not driven by sample changes.
#   v1  the paper's model: different controls in the two nuisance models
#   v2  v1 with the same controls in both nuisance models
#   v3  v2 + the zone's own technologies from zones.yaml (nuclear,
#       batteries, coal, hydro reservoirs)
#   v4  v3 + neighbours' residual load
#   v5  v4 + public holidays and ramps
# Every control added from v3 on enters both nuisance models. GB runs
# v1 to v5; the other zones run v3 to v5.
MODELS = ("v1", "v2", "v3", "v4", "v5")
DEFAULT_MODEL = "v5"

# Bootstrap seed: draw i of window w always resamples the same rows, so
# different versions are compared on identical draws.
BOOTSTRAP_SEED = 20261212

# Smoothing of the plotted curves over neighbouring windows (Gaussian
# sigma, in windows); 0 means none. Display only: estimates, averages
# and step changes are never smoothed. The UK replication keeps the
# paper's own rule instead (see the DML scripts).
PLOT_SMOOTHING_SIGMA = 1


def version_controls(model, zone):
    """Return the extra controls and whether both models share them.

    The first value is the list of controls added to the paper's
    controls, the second is True when both nuisance models use one
    shared control list.
    """
    own = [c for c in schema.OPTIONAL if c in get_zone(zone)["extra_controls"]]
    neighbours = [schema.NEIGHBOUR_RESIDUAL_LOAD]
    calendar = [
        c for c in schema.COMMON_CONTROLS if c != schema.NEIGHBOUR_RESIDUAL_LOAD
    ]  # holiday, ramps
    if model == "v1":
        return [], False
    if model == "v2":
        return [], True
    if model == "v3":
        return own, True
    if model == "v4":
        return own + neighbours, True
    return own + neighbours + calendar, True  # v5


def filter_period(df, settings):
    """Keep only rows inside the analysis period.

    df must have a timezone-aware DatetimeIndex.
    """
    if settings["period_start"] is None:
        return df
    local_dates = df.index.tz_convert(settings["timezone"]).tz_localize(None)
    start = pd.Timestamp(settings["period_start"])
    end = pd.Timestamp(settings["period_end"]) + pd.Timedelta(days=1)
    return df[(local_dates >= start) & (local_dates < end)]


def smooth(values, sigma):
    """Smooth values over neighbouring windows; sigma 0 returns them."""
    if sigma == 0:
        return np.asarray(values)
    return gaussian_filter1d(values, sigma=sigma)


def get_analysis_settings(zone=None):
    """Return the settings for one zone and model version.

    The zone defaults to the ZONE environment variable, otherwise to the
    UK replication. The version comes from MODEL (default v5).
    """
    zone = zone or os.environ.get("ZONE", "UK")
    n_iter = int(os.environ.get("N_ITER", 100))
    if zone == "UK":
        return {
            "zone": "UK",
            "data_path": ROOT / "data" / "market_impact_renewables.csv",
            "index_col": "Date",
            "cols": UK_COLUMNS,
            "output_dir": ROOT / "outputs" / "UK",
            "file_suffix": "_apx",
            "currency": "GBP",
            # The original UK setup includes all hours for solar.
            "solar_daylight_only": False,
            "n_iterations": n_iter,
            # None means the original scripts' smoothing rules, which
            # reproduce the paper's figures.
            "plot_smoothing_sigma": None,
            "period_start": None,
            "period_end": None,
            "timezone": None,
            "window_size": 10000,
            "step_size": 1000,
            "extra_controls": None,
            "same_controls": False,
            "seed": BOOTSTRAP_SEED,
        }
    model = os.environ.get("MODEL", DEFAULT_MODEL)
    if model not in MODELS:
        raise ValueError(f"MODEL must be one of {MODELS}, got {model!r}")
    period_start, period_end = PERIOD
    # For example 2020-2025_w5000_v3.
    label = f"{period_start[:4]}-{period_end[:4]}_w{WINDOW_SIZE}_{model}"
    extra_controls, same_controls = version_controls(model, zone)
    return {
        "zone": zone,
        "data_path": ROOT / "data" / "processed" / f"{zone}.csv",
        "index_col": schema.TIMESTAMP,
        # Processed files already use the standard names.
        "cols": {c: c for c in schema.COLUMNS},
        "output_dir": ROOT / "outputs" / zone / label,
        "file_suffix": "",
        "currency": "EUR",
        # Solar model: only hours with the sun above the horizon.
        "solar_daylight_only": True,
        "n_iterations": n_iter,
        "plot_smoothing_sigma": PLOT_SMOOTHING_SIGMA,
        "period_start": period_start,
        "period_end": period_end,
        "timezone": get_zone(zone)["timezone"],
        "window_size": WINDOW_SIZE,
        "step_size": STEP_SIZE,
        "extra_controls": extra_controls,
        "same_controls": same_controls,
        "seed": BOOTSTRAP_SEED,
    }
