"""Standard column names for every processed zone dataset."""

# Dataset index.
TIMESTAMP = "timestamp_utc"  # start of the hour, UTC

# Market and system data (ENTSO-E), all converted to 1 hour periods.
PRICE = "price"  # day-ahead price in EUR/MWh (converted where needed)
LOAD_FORECAST = "load_forecast"  # day-ahead load forecast in MW
WIND_FORECAST = "wind_forecast"  # onshore + offshore wind forecast, MW
SOLAR_FORECAST = "solar_forecast"  # solar forecast in MW
WIND_CAPACITY = "wind_capacity"  # installed wind capacity in MW
SOLAR_CAPACITY = "solar_capacity"  # installed solar capacity in MW

# Fuel and carbon (not ENTSO-E): daily values mapped to hours.
# Gas: EUR/MWh, the zone's gas hub price, or the effective (capped)
# price where the zone has a gas cap in zones.yaml.
GAS_PRICE = "gas_price"
CO2_PRICE = "co2_price"  # carbon price in EUR per tonne

# Derived.
WIND_PENETRATION = "wind_penetration"  # wind / load forecast * 100
SOLAR_PENETRATION = "solar_penetration"  # solar / load forecast * 100

# Calendar (local time of the zone).
HOUR = "hour"  # 0 to 23
DAY_OF_WEEK = "day_of_week"  # 0 = Monday ... 6 = Sunday
MONTH = "month"  # 1 to 12
YEAR = "year"
DAYLIGHT_HOURS = "daylight_hours"  # sunrise to sunset
# 1 if the sun is above the horizon at mid-hour (daylight_location).
SUN_UP = "sun_up"

# Core columns: every zone has these, in this order (excluding the
# timestamp index).
COLUMNS = [
    PRICE,
    LOAD_FORECAST,
    WIND_FORECAST,
    SOLAR_FORECAST,
    WIND_CAPACITY,
    SOLAR_CAPACITY,
    GAS_PRICE,
    CO2_PRICE,
    WIND_PENETRATION,
    SOLAR_PENETRATION,
    HOUR,
    DAY_OF_WEEK,
    MONTH,
    YEAR,
    DAYLIGHT_HOURS,
    SUN_UP,
]

# Core inputs that must be present for an hour to be kept (calendar and
# penetration are calculated from the index and these).
REQUIRED = [
    PRICE,
    LOAD_FORECAST,
    WIND_FORECAST,
    SOLAR_FORECAST,
    WIND_CAPACITY,
    SOLAR_CAPACITY,
    GAS_PRICE,
    CO2_PRICE,
]

# Zone-specific controls, as listed in zones.yaml (extra_controls).
# API2 coal in EUR per tonne (converted from USD), lagged like gas
# (DE_LU, PL).
COAL_PRICE = "coal_price"
# Available nuclear capacity in MW: operating units minus outages
# (DE_LU, FR, GB, ES, FI).
NUCLEAR_AVAILABLE = "nuclear_available"
# Hydro reservoir filling in MWh, weekly, lagged one week (ES and FR
# their own; FI and DK_1 the Nordic total).
HYDRO_RESERVOIR = "hydro_reservoir"
# Large-scale battery power capacity in MW, annual values stepped
# monthly (GB, DE_LU, FR).
BATTERY_CAPACITY = "battery_capacity"

OPTIONAL = [COAL_PRICE, NUCLEAR_AVAILABLE, HYDRO_RESERVOIR, BATTERY_CAPACITY]

# Controls built for every zone.
# 1 on national public holidays (GB: union of England, Wales, Scotland
# and Northern Ireland), local date.
HOLIDAY = "holiday"
LOAD_RAMP = "load_forecast_ramp"  # load forecast minus previous hour's
# Ramps of the wind and solar forecasts; each is left out of its own
# technology's model.
WIND_RAMP = "wind_forecast_ramp"
SOLAR_RAMP = "solar_forecast_ramp"
# Sum over neighbours of load minus wind minus solar forecasts, MW.
NEIGHBOUR_RESIDUAL_LOAD = "neighbour_residual_load"

COMMON_CONTROLS = [HOLIDAY, LOAD_RAMP, WIND_RAMP, SOLAR_RAMP, NEIGHBOUR_RESIDUAL_LOAD]

# Diagnostic columns kept in the dataset but not used as controls.
NEIGHBOUR_LOAD = "neighbour_load_forecast"
NEIGHBOUR_WIND = "neighbour_wind_forecast"
NEIGHBOUR_SOLAR = "neighbour_solar_forecast"
DIAGNOSTIC = [NEIGHBOUR_LOAD, NEIGHBOUR_WIND, NEIGHBOUR_SOLAR]


def check_extras(extras):
    """Raise an error for unknown zone-specific controls (typos)."""
    unknown = [c for c in extras if c not in OPTIONAL]
    if unknown:
        raise ValueError(f"Unknown optional columns: {unknown}")


def dataset_cols(extras=()):
    """Return the columns of a zone's dataset, in order.

    Core columns, controls for every zone, the zone's own controls and
    the diagnostics.
    """
    check_extras(extras)
    return COLUMNS + COMMON_CONTROLS + [c for c in OPTIONAL if c in extras] + DIAGNOSTIC


def required_cols(extras=()):
    """Return the inputs that must be present for an hour to be kept.

    The diagnostics follow from the neighbour residual load.
    """
    check_extras(extras)
    return REQUIRED + COMMON_CONTROLS + [c for c in OPTIONAL if c in extras]


def check_columns(df, extras=()):
    """Check a zone's dataset has the standard columns, in order."""
    expected = dataset_cols(extras)
    missing = [c for c in expected if c not in df.columns]
    unexpected = [c for c in df.columns if c not in expected]
    if missing or unexpected:
        raise ValueError(f"Missing columns: {missing}. " f"Unexpected columns: {unexpected}.")
    if list(df.columns) != expected:
        raise ValueError("Columns are present but not in the standard order.")
