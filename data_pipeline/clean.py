"""Combine one zone's raw ENTSO-E files into one hourly table.

Energinet (DK_1) and Fingrid (FI) provide capacity where ENTSO-E falls
short, and GB uses its own sources (gb_sources.py). The table has a UTC
time index.

Run from the repo root:

    uv run python -m data_pipeline.clean --zone DE_LU
"""

import argparse

import pandas as pd

from data_pipeline import schema
from data_pipeline.gb_sources import gb_load_forecast, gb_price
from zone_settings import ROOT, get_zone

RAW_DIR = ROOT / "data" / "raw" / "entsoe"
SOURCE_DIR = ROOT / "data" / "external" / "source"
ENERGINET_FILE = SOURCE_DIR / "energinet" / "capacity_per_municipality.csv"
# Energinet municipality numbers by price area; anything outside these
# ranges (e.g. code 1) is excluded.
ENERGINET_AREAS = {"DK_1": (410, 860), "DK_2": (101, 400)}
FINGRID_DIR = SOURCE_DIR / "fingrid"
# Fingrid dataset IDs: 268 = wind capacity used in its wind forecast,
# 267 = solar capacity used in its solar forecast.
FINGRID_DATASETS = {schema.WIND_CAPACITY: "268", schema.SOLAR_CAPACITY: "267"}
DESNZ_FILE = SOURCE_DIR / "desnz" / "Regional_installed_capacity_MW_2003-2025.xlsx"
GB_COUNTRIES = ["England", "Wales", "Scotland"]
DESNZ_COLS = {"on": "Onshore Wind", "off": "Offshore Wind [note 4]", "pv": "Solar PV"}
DESNZ_FIRST_YEAR = 2019  # end of 2019 = January 2020 value


def read_series(code, series):
    """Combine all yearly raw files of one series, sorted by time."""
    files = sorted((RAW_DIR / code).glob(f"{series}_*.csv"))
    if not files:
        raise FileNotFoundError(f"No raw files for {series} in {RAW_DIR/code}")
    df = pd.concat(pd.read_csv(f, index_col=0) for f in files)
    df.index = pd.to_datetime(df.index, utc=True)
    df = df[~df.index.duplicated(keep="first")]
    return df.sort_index()


def hourly_index(zone):
    """Return the zone's hourly UTC index.

    Hourly values for the whole period allow 15-minute data to be merged
    later.
    """
    return pd.date_range(zone["start"], zone["end"], freq="h", inclusive="left").tz_convert("UTC")


def to_hourly(df, index):
    """Average values to hours.

    Hourly values stay the same; 15-minute values are averaged across
    the hour.
    """
    return df.resample("h").mean().reindex(index)


def clean_price(code, index, zone):
    """Return the cleaned day-ahead price."""
    if zone["data_source"] == "gb":
        return gb_price(index, zone["timezone"])
    raw = read_series(code, "price")
    # Only the zone's period.
    raw = raw[(raw.index >= index.min()) & (raw.index < index.max() + pd.Timedelta(hours=1))]
    currencies = set(raw["Currency"].dropna())
    if currencies != {"EUR"}:  # check to ensure consistent currencies
        raise NotImplementedError(
            f"{code}: non-EUR prices found {currencies}; add FX conversion first"
        )
    # Rename to standard column name.
    return to_hourly(raw[["Price"]], index).rename(columns={"Price": schema.PRICE})


def clean_load_forecast(code, index, zone):
    """Return the cleaned day-ahead load forecast."""
    raw = read_series(code, "load_forecast")
    hourly = to_hourly(raw[["Forecasted Load"]], index)["Forecasted Load"]
    if zone["data_source"] == "gb":
        return gb_load_forecast(index, hourly)
    return hourly.to_frame(schema.LOAD_FORECAST)


def clean_wind_solar(code, index):
    """Return the cleaned wind and solar forecasts."""
    raw = read_series(code, "wind_solar_forecast")
    if "Wind Offshore" not in raw.columns:  # for zones without offshore wind
        raw["Wind Offshore"] = 0.0
    # Offshore not yet reported before its first value -> 0; later gaps
    # stay missing (dropped).
    first = raw["Wind Offshore"].first_valid_index()
    if first is not None:
        raw.loc[raw.index < first, "Wind Offshore"] = 0.0
    hourly = to_hourly(raw[["Solar", "Wind Onshore", "Wind Offshore"]], index)
    return pd.DataFrame(
        {
            # Combine wind onshore and wind offshore.
            schema.WIND_FORECAST: hourly["Wind Onshore"] + hourly["Wind Offshore"],
            schema.SOLAR_FORECAST: hourly["Solar"],
        },
        index=index,
    )


def annual_capacity(code, tz):
    """Return annual wind and solar capacity from ENTSO-E."""
    raw = read_series(code, "capacity")
    if "Wind Offshore" not in raw.columns:
        raw["Wind Offshore"] = 0.0
    years = raw.index.tz_convert(tz).year
    annual = pd.DataFrame(
        {
            schema.WIND_CAPACITY: (raw["Wind Onshore"] + raw["Wind Offshore"].fillna(0)).values,
            schema.SOLAR_CAPACITY: raw["Solar"].values,
        },
        index=years,
    )
    return annual[~annual.index.duplicated(keep="last")].sort_index()


def energinet_capacity(code):
    """Return annual capacity from Energinet.

    Used for DK_1, where the ENTSO-E data is missing.
    """
    lo, hi = ENERGINET_AREAS[code]
    raw = pd.read_csv(ENERGINET_FILE, parse_dates=["Month"])
    raw = raw[raw["MunicipalityNo"].between(lo, hi)]
    jan = raw[raw["Month"].dt.month == 1]  # January snapshot, same timing as ENTSO-E
    annual = jan.groupby(jan["Month"].dt.year)[
        ["OnshoreWindCapacity", "OffshoreWindCapacity", "SolarPowerCapacity"]
    ].sum()
    return pd.DataFrame(
        {
            schema.WIND_CAPACITY: annual["OnshoreWindCapacity"] + annual["OffshoreWindCapacity"],
            schema.SOLAR_CAPACITY: annual["SolarPowerCapacity"],
        }
    )


def _read_fingrid(dataset):
    """Read one Fingrid capacity file.

    Hourly, UTC, semicolon-separated, with the value in the third
    column.
    """
    path = next(FINGRID_DIR.glob(f"{dataset}_*.csv"))
    df = pd.read_csv(path, sep=";")
    return pd.Series(
        df.iloc[:, 2].values, index=pd.to_datetime(df["startTime"], utc=True)
    ).sort_index()


def fingrid_capacity(tz):
    """Return annual capacity from Fingrid (Finland).

    ENTSO-E solar capacity is far too low for Finland. Uses the value at
    the first hour of each January.
    """
    cols = {}
    for col, dataset in FINGRID_DATASETS.items():
        local = _read_fingrid(dataset).tz_convert(tz)
        jan = local[local.index.month == 1]
        cols[col] = jan.groupby(jan.index.year).first()
    return pd.DataFrame(cols)


def desnz_capacity():
    """Return annual capacity from DESNZ (GB).

    End-of-year values for England, Wales and Scotland, shifted so the
    end of year Y becomes the January value of year Y+1.
    """
    rows = {}
    for sheet in pd.ExcelFile(DESNZ_FILE).sheet_names:
        if not sheet.startswith("MW") or int(sheet[2:]) < DESNZ_FIRST_YEAR:
            continue
        year_end = int(sheet[2:])
        df = pd.read_excel(DESNZ_FILE, sheet_name=sheet, header=6, index_col=0)
        df.index = df.index.astype(str).str.strip()
        df = df.apply(pd.to_numeric, errors="coerce").fillna(0)  # "[x]" cells become 0
        gb = df.loc[GB_COUNTRIES, list(DESNZ_COLS.values())].sum()
        rows[year_end + 1] = {
            schema.WIND_CAPACITY: gb[DESNZ_COLS["on"]] + gb[DESNZ_COLS["off"]],
            schema.SOLAR_CAPACITY: gb[DESNZ_COLS["pv"]],
        }
    return pd.DataFrame(rows).T.sort_index()


def check_capacity(annual, code):
    """Check annual capacity for missing years and exact repeats.

    Returns the years that repeat the previous year, so the
    interpolation treats them as missing.
    """
    missing = sorted(set(range(annual.index.min(), annual.index.max() + 1)) - set(annual.index))
    if missing:
        raise ValueError(f"{code}: capacity missing for years {missing}")
    repeats = set()
    for col in annual.columns:
        change = annual[col].pct_change()
        for year, c in change.dropna().items():
            if c == 0:
                repeats.add(year)
                print(
                    f"WARNING {code} {col}: {year} identical to {year - 1}, "
                    "treated as missing (extrapolated)"
                )
    return repeats


def clean_capacity(code, zone, index):
    """Return hourly capacity, interpolated monthly.

    Monthly steps between consecutive January values; each hour gets the
    value of its local month.
    """
    tz = zone["timezone"]
    if zone["capacity_source"] == "energinet":
        annual = energinet_capacity(code)
    elif zone["capacity_source"] == "fingrid":
        annual = fingrid_capacity(tz)
    elif zone["capacity_source"] == "desnz":
        annual = desnz_capacity()
    else:
        annual = annual_capacity(code, tz)
    repeats = check_capacity(annual, code)
    local = index.tz_convert(tz)
    months = pd.period_range(
        local.min().strftime("%Y-%m"), local.max().strftime("%Y-%m"), freq="M"
    )
    monthly = {}
    for m in months:
        y = m.year
        if y not in annual.index:
            raise ValueError(f"{code}: no capacity for {y}")
        if y + 1 in annual.index and y + 1 not in repeats:
            step = annual.loc[y + 1] - annual.loc[y]  # interpolate to next January
        elif y - 1 in annual.index:
            step = annual.loc[y] - annual.loc[y - 1]  # carry previous year's growth
        else:
            raise ValueError(f"{code}: cannot interpolate capacity for {y}")
        monthly[m] = (annual.loc[y] + (m.month - 1) / 12 * step).round()
    monthly = pd.DataFrame(monthly).T
    hour_month = local.tz_localize(None).to_period("M")  # local month of each hour
    return pd.DataFrame(monthly.loc[hour_month].values, index=index, columns=monthly.columns)


def clean_zone(code):
    """Return the combined hourly ENTSO-E data for one zone."""
    zone = get_zone(code)
    index = hourly_index(zone)
    index.name = schema.TIMESTAMP
    parts = [
        clean_price(code, index, zone),
        clean_load_forecast(code, index, zone),
        clean_wind_solar(code, index),
        clean_capacity(code, zone, index),
    ]
    return pd.concat(parts, axis=1)


def missing_report(df, tz):
    """Return the number of missing values per local year."""
    return df.isna().groupby(df.index.tz_convert(tz).year).sum()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--zone", required=True)
    args = parser.parse_args()
    out = clean_zone(args.zone)
    print(out.head(3), "\n", out.shape)
    print(missing_report(out, get_zone(args.zone)["timezone"]).to_string())
