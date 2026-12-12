"""GB-specific hourly sources.

GB stopped publishing on ENTSO-E on 15 June 2021. The price is the N2EX
(Nord Pool) GB day-ahead auction, from two files of the same series:

- 2020 to 20 Sep 2021: "Day-Ahead Nordpool Price" in the original paper
  file (UK local time);
- from 20 Sep 2021 22:00 UTC: the NESO data portal file (UTC; NESO keeps
  a rolling 5 years only).

Both files match exactly where they overlap (22,624 hours, Sep 2021 to
Apr 2024).
"""

import numpy as np
import pandas as pd

from data_pipeline import schema
from data_pipeline.fx import to_eur
from zone_settings import ROOT

PAPER_FILE = ROOT / "data" / "market_impact_renewables.csv"
N2EX_FILE = ROOT / "data" / "external" / "source" / "n2ex" / "UK_nordpool_dayahead_prices.csv"
NESO_DIR = ROOT / "data" / "external" / "source" / "neso"
ND_FILE = NESO_DIR / "1b-incentive.csv"
EMBEDDED_FILE = ROOT / "data" / "raw" / "neso" / "embedded_forecast.csv"
GB_TZ = "Europe/London"
# ENTSO-E before, NESO from here.
LOAD_SWITCH = pd.Timestamp("2021-04-01", tz=GB_TZ).tz_convert("UTC")


def read_n2ex_neso(path=N2EX_FILE):
    """Read the NESO price file.

    One row per hour, with "Delivery Period" like "22:00 - 23:00", times
    in UTC.
    """
    df = pd.read_csv(path)
    t = pd.to_datetime(df["Date"] + " " + df["Delivery Period"].str[:5]).dt.tz_localize("UTC")
    return pd.Series(df["Price"].astype(float).values, index=t).sort_index()


def read_n2ex_paper(path=PAPER_FILE):
    """Read the price from the paper file.

    Half-hourly rows in UK local time; the auction is hourly, so only
    the full-hour rows are kept. The repeated autumn clock-change hour
    appears only once and cannot be assigned, so it is dropped (NaT).
    """
    df = pd.read_csv(path, usecols=["Date", "Day-Ahead Nordpool Price"])
    df = df[pd.to_datetime(df["Date"]).dt.minute == 0].drop_duplicates("Date")
    local = pd.to_datetime(df["Date"]).dt.tz_localize(
        "Europe/London", ambiguous="NaT", nonexistent="NaT"
    )
    s = pd.Series(df["Day-Ahead Nordpool Price"].astype(float).values, index=local)
    s = s[s.index.notna()]
    s.index = s.index.tz_convert("UTC")
    return s.sort_index()


def gb_price_gbp():
    """Return one hourly GBP price series.

    The paper file until the NESO file starts, NESO after.
    """
    neso = read_n2ex_neso()
    paper = read_n2ex_paper()
    return pd.concat([paper[paper.index < neso.index.min()], neso]).sort_index()


def gb_price(index, tz):
    """Return the GB price in EUR on the zone's hourly index.

    Converted with the ECB rate of the delivery day.
    """
    gbp = gb_price_gbp().reindex(index)
    local_dates = index.tz_convert(tz).tz_localize(None)
    return pd.DataFrame({schema.PRICE: to_eur(gbp.values, local_dates)}, index=index)


def settlement_to_utc(dates, periods):
    """Convert settlement date and period to UTC.

    Returns the start of the half hour; period 1 starts at local
    midnight.
    """
    midnight = pd.to_datetime(pd.Series(dates).astype(str).str[:10]).dt.tz_localize(GB_TZ)
    start = midnight.dt.tz_convert("UTC") + pd.to_timedelta(
        (pd.Series(periods).values - 1) * 30, unit="min"
    )
    return pd.DatetimeIndex(start)


def read_nd_forecast(path=ND_FILE):
    """Read the NESO national demand forecast (half-hourly, UTC).

    Excludes embedded generation. Days with broken settlement period
    numbering (October clock changes 2021 and 2022) are dropped.
    """
    df = pd.read_csv(
        path, encoding="utf-8-sig", usecols=["Date", "Settlement_Period", "Demand_Forecast"]
    )
    n = df.groupby("Date")["Settlement_Period"].agg(["size", "nunique"])
    day = pd.to_datetime(n.index)
    expected = (
        (day + pd.Timedelta(days=1)).tz_localize(GB_TZ) - day.tz_localize(GB_TZ)
    ) / pd.Timedelta(minutes=30)
    bad = n.index[(n["size"] != n["nunique"]) | (n["size"] != expected.values)]
    if len(bad):
        print(
            f"NESO demand forecast: dropping {len(bad)} days with broken period "
            f"numbering: {list(bad)}"
        )
    df = df[~df["Date"].isin(bad)]
    return pd.Series(
        df["Demand_Forecast"].astype(float).values,
        index=settlement_to_utc(df["Date"], df["Settlement_Period"]),
    ).sort_index()


def read_embedded(path=EMBEDDED_FILE):
    """Read the embedded wind and solar forecasts.

    As extracted by extract_neso_embedded.py.
    """
    df = pd.read_csv(path, index_col=0)
    df.index = pd.to_datetime(df.index, utc=True)
    return df


def gb_load_forecast(index, entsoe_hourly):
    """Return the GB day-ahead load forecast on the zone's hourly index.

    ENTSO-E before April 2021; NESO national demand plus embedded wind
    and solar from April 2021, where an hour is only kept if both half
    hours exist.
    """
    emb = read_embedded()
    # NaN where any part is missing.
    total = read_nd_forecast() + emb["embedded_wind"] + emb["embedded_solar"]
    hourly = total.resample("h")
    neso = hourly.mean().where(hourly.count() == 2).reindex(index)
    values = np.where(index < LOAD_SWITCH, entsoe_hourly.reindex(index).values, neso.values)
    out = pd.DataFrame({schema.LOAD_FORECAST: values}, index=index)
    print(f"GB load forecast: {out[schema.LOAD_FORECAST].isna().sum()} hours missing")
    return out
