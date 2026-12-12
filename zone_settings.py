"""Read config/zones.yaml and return checked settings for one zone.

All scripts and notebooks get zone settings from here.
"""

from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import yaml

from data_pipeline import schema

ROOT = Path(__file__).resolve().parent  # the repo root
CONFIG_PATH = ROOT / "config" / "zones.yaml"

ZONE_KEYS = {
    "name",
    "entsoe_code",
    "timezone",
    "start_date",
    "end_date",
    "daylight_location",
    "gas_series",
    "co2_series",
    "gas_cap",
    "extra_controls",
    "neighbours",
    "capacity_source",
    "data_source",
}
GAS_CAPS = {None, "iberian"}  # allowed values for gas_cap
CAPACITY_SOURCES = {"entsoe", "energinet", "fingrid", "desnz"}
DATA_SOURCES = {"entsoe", "gb"}


def _load_config():
    """Load zones.yaml."""
    with open(CONFIG_PATH) as f:
        return yaml.safe_load(f)


def list_zones():
    """Return the codes of all zones in zones.yaml."""
    return list(_load_config()["zones"])


def get_zone(code):
    """Return the checked settings for one zone, ready for use."""
    config = _load_config()
    zones = config["zones"]
    series = config["external_series"]

    if code not in zones:
        raise KeyError(f"Zone {code!r} not in zones.yaml. " f"Available: {list(zones)}")
    zone = dict(zones[code])

    # Check that every key is present and there are no typos.
    missing = ZONE_KEYS - zone.keys()
    unexpected = zone.keys() - ZONE_KEYS
    if missing or unexpected:
        raise ValueError(
            f"{code}: missing keys {sorted(missing)}, " f"unexpected keys {sorted(unexpected)}"
        )

    # Check that the values make sense.
    ZoneInfo(zone["timezone"])  # raises an error for an unknown timezone
    schema.check_extras(zone["extra_controls"])
    for key in ("gas_series", "co2_series"):
        if zone[key] not in series:
            raise ValueError(f"{code}: {key} {zone[key]!r} not in " "external_series")
    if zone["gas_cap"] not in GAS_CAPS:
        raise ValueError(f"{code}: gas cap must be one of {GAS_CAPS}")
    if zone["capacity_source"] not in CAPACITY_SOURCES:
        raise ValueError(f"{code}: capacity_source must be one of " f"{CAPACITY_SOURCES}")
    if zone["data_source"] not in DATA_SOURCES:
        raise ValueError(f"{code}: data_source must be one of " f"{DATA_SOURCES}")

    # Convert the entries in zones.yaml for further use; the end date
    # becomes exclusive.
    tz = zone["timezone"]
    zone["start"] = pd.Timestamp(zone["start_date"], tz=tz)
    zone["end"] = pd.Timestamp(zone["end_date"], tz=tz) + pd.Timedelta(days=1)
    if zone["start"] >= zone["end"]:
        raise ValueError(f"{code}: start_date must be before end_date")
    # Paths to the clean daily gas and carbon price files.
    zone["gas_file"] = ROOT / series[zone["gas_series"]]["file"]
    zone["co2_file"] = ROOT / series[zone["co2_series"]]["file"]
    zone["code"] = code
    return zone


def get_external(key):
    """Return the settings for one external daily series.

    For example the carbon and gas prices.
    """
    series = _load_config()["external_series"]
    if key not in series:
        raise KeyError(f"External series {key!r} not in zones.yaml. " f"Available: {list(series)}")
    entry = dict(series[key])
    entry["file"] = ROOT / entry["file"]
    entry["source"] = ROOT / entry["source"]
    entry["key"] = key
    return entry
