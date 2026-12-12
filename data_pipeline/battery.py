"""Large-scale battery power capacity (MW) per zone and hour.

Run from the repo root:

    uv run python -m data_pipeline.battery --zone GB

Choices documented here:
1. GB and FR publish one value per year. The value for year Y is used as
   January of Y+1 and interpolated monthly in between, the same timing
   as wind/solar capacity.
2. DE_LU (Battery Charts) publishes month-end values. The value at the
   end of month m is used for month m+1.
3. GB is the UK total (DUKES 5.16 has no Northern Ireland split), unlike
   GB wind/solar capacity.
"""

import argparse

import pandas as pd

from data_pipeline import schema
from data_pipeline.clean import hourly_index
from zone_settings import get_external, get_zone

GW_TO_MW = 1000
DUKES_ROW = "Battery storage - grid scale [note 2]"
BATTERY_CHARTS_COL = "Large-scale Storage"


def read_dukes(source):
    """DUKES 5.16 table C (power capacity, MW): {January year: MW}."""
    df = pd.read_excel(source, sheet_name="5.16", header=None)
    start = df.index[df[0].astype(str).str.startswith("Table 5.16.C")][0]
    table = df.loc[start + 1 :].set_index(0)
    years = table.loc["Storage type"].astype(int)
    mw = table.loc[DUKES_ROW].astype(float)
    return pd.Series(mw.values, index=years.values + 1)


def read_rte(source):
    """RTE yearly injection capacity (MW): {January year: MW}.

    The file uses semicolons and decimal commas.
    """
    df = pd.read_csv(source, sep=";", decimal=",", encoding="utf-8-sig")
    return pd.Series(df["Valeur (MW)"].astype(float).values, index=df["Date"].astype(int) + 1)


def read_battery_charts(source):
    """Battery Charts cumulative power (GW, month-end): {month: MW}.

    The end of month m is used for month m+1.
    """
    df = pd.read_csv(source, parse_dates=["Date"])
    s = df.set_index("Date")[BATTERY_CHARTS_COL] * GW_TO_MW
    s.index = s.index.to_period("M") + 1
    return s.round()


def january_to_monthly(jan):
    """January values -> one value per month, linear in between."""
    jan = jan.copy()
    jan.index = pd.PeriodIndex([f"{y}-01" for y in jan.index], freq="M")
    months = pd.period_range(jan.index.min(), jan.index.max(), freq="M")
    return jan.reindex(months).interpolate().round()


READERS = {"battery_gb": read_dukes, "battery_fr": read_rte, "battery_de_lu": read_battery_charts}
ANNUAL = {"battery_gb", "battery_fr"}


def monthly_series(key, rebuild=False):
    """Return the clean monthly series for one source.

    Saved like the daily gas and carbon files.
    """
    ext = get_external(key)
    if ext["file"].exists() and not rebuild:
        s = pd.read_csv(ext["file"], index_col=0).iloc[:, 0]
        s.index = pd.PeriodIndex(s.index, freq="M")
        return s
    s = READERS[key](ext["source"])
    if key in ANNUAL:
        s = january_to_monthly(s)
    s.index.name = "month"
    s.name = key
    ext["file"].parent.mkdir(parents=True, exist_ok=True)
    s.to_csv(ext["file"])
    return s


def battery_for_zone(code, index, rebuild=False):
    """Map the monthly capacity onto a zone's hours.

    Every hour gets the value of its local month.
    """
    tz = get_zone(code)["timezone"]
    monthly = monthly_series(f"battery_{code.lower()}", rebuild)
    hour_month = index.tz_convert(tz).tz_localize(None).to_period("M")
    missing = sorted(set(hour_month.unique()) - set(monthly.index))
    if missing:
        more = " ..." if len(missing) > 3 else ""
        raise ValueError(f"{code}: no battery capacity for months {missing[:3]}{more}")
    return pd.Series(monthly.reindex(hour_month).values, index=index, name=schema.BATTERY_CAPACITY)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--zone", required=True)
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()
    index = hourly_index(get_zone(args.zone))
    out = battery_for_zone(args.zone, index, args.rebuild)
    print(out.resample("YS").first())
