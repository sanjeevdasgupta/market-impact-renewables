"""Convert GBP or USD values to EUR with the ECB rate of the same date.

The date is the local date. The ECB publishes on business days only, so
rates are carried forward over weekends and holidays.
"""

import pandas as pd

from zone_settings import get_external


def read_ecb(source):
    """Read the ECB daily reference rate (per 1 EUR).

    Empty rows are ECB holidays.
    """
    df = pd.read_csv(source)
    s = pd.Series(
        pd.to_numeric(df.iloc[:, 2], errors="coerce").values, index=pd.to_datetime(df["DATE"])
    )
    return s.dropna().sort_index()


def per_eur_daily(currency):
    """Return one rate for every calendar day.

    currency matches the external_series key fx_{currency} in
    zones.yaml.
    """
    fx = read_ecb(get_external(f"fx_{currency}")["source"])
    return fx.reindex(pd.date_range(fx.index.min(), fx.index.max(), freq="D")).ffill()


def to_eur(values, dates, currency="gbp"):
    """Convert values to EUR with the ECB rate of their date.

    dates gives the calendar date each value belongs to (e.g. the local
    delivery date of an hour).
    """
    rate = per_eur_daily(currency).reindex(pd.DatetimeIndex(dates).normalize())
    if rate.isna().any():
        raise ValueError(f"fx: no ECB {currency.upper()} rate for some dates")
    return values / rate.values
