"""Turn the external sources (gas, carbon) into daily series and hours.

Clean daily series are saved under data/external/ and then mapped onto a
zone's hours.

Run from the repo root:

    uv run python -m data_pipeline.load_external --zone DE_LU

Choices documented here:
1. Gas price = front-month TTF futures, not day-ahead gas
- Interpretation: the control measures the expected near-term gas price
  level and not tomorrow's actual gas cost.
- Advantage: front-month futures react much less to next-day weather
  than day-ahead so the control is less likely to absorb part of the
  wind/solar effect
- Limitations: short gas price spikes (e.g. cold snaps) are only partly
  captured, and the series jumps slightly around month ends when it
  switches to the next contract

2. Price lag of 2 days (PRICE_LAG_DAYS = 2):
- The day-ahead power auction for delivery day D closes around noon on
  D-1, after the day-ahead wind/solar forecasts for D are published. A
  gas or carbon close from D-1 is set after both, so it could react to
  the forecast (e.g. high wind -> less gas burn -> lower gas price) and
  absorb part of the effect we are trying to estimate
- With a 2-day lag, day D gets the last price dated D-2 or earlier,
  which was set before the forecast for D existed. Cost: a slightly
  staler control, mainly visible in 2022.
- Robustness check: rerun with PRICE_LAG_DAYS = 1. On 2019-2025 data the
  two gas series differ by EUR 1.46/MWh on average (correlation 0.995)

3. Carbon price = EEX primary auction prices: contract T3PA only,
   successful auctions only, same-day auctions averaged. Prices are
   carried forward between auctions; the longest gap is the Phase 3 to 4
   break ending 29 January 2021.

4. Spain uses the MIBGAS-ES Index (daily, PVB), a spot price, because it
   is the price the gas cap formula uses and no free month-ahead history
   exists; this is a known difference from the TTF front-month used for
   the other zones.

5. Iberian gas cap: gas price = min(lagged MIBGAS, monthly reference
   price) from 15 Jun 2022 to 31 Dec 2023; plants were compensated for
   the difference, so this is the gas cost that drove power prices.

6. GB gas = NBP front-quarter futures (Investing.com has no monthly NBP
   series). It follows the local-hub logic used for Spain; unlike the
   front-month TTF used for the other zones, it's a quarterly contract.
   Checks: no systematic jumps when the contract rolls at quarter
   starts, and a daily correlation of 0.988 with TTF.

7. GB carbon = EU ETS auctions until 18 May 2021 (GB generators were in
   the EU ETS until the end of 2020, and the UK ETS had no market price
   before its first auction), then UK ETS auctions (ICE), converted to
   EUR with the auction day's ECB rate. The £18/t Carbon Price Support
   is left out: it's a constant over the whole period, so it doesn't
   affect the estimates.

8. Coal price (DE_LU and PL only) = Rotterdam coal futures (API2,
   Investing.com), USD/t converted to EUR/t with the ECB reference rate
   of the same date (carried forward over ECB holidays). Used only where
   coal sets prices in many hours (hard coal and lignite in DE_LU and
   PL), and lagged by PRICE_LAG_DAYS like gas and carbon for the same
   reason.
- The file covers 2 Dec 2019 to 31 Dec 2025 with no gaps longer than a
  weekend; many days show zero volume, so those prices are settlement
  values rather than traded prices.
- Lignite has no market price, so this only controls for hard coal
  costs; lignite plants are covered by the carbon price.
"""

import argparse
import re

import pandas as pd
import pdfplumber

from data_pipeline import schema
from data_pipeline.clean import hourly_index
from data_pipeline.fx import to_eur
from zone_settings import get_external, get_zone

PRICE_LAG_DAYS = 2
FIRST_EUA_YEAR = 2017
MAX_FILL_WARN_DAYS = 7  # warn when a price is carried forward longer than this

# Iberian gas cap: monthly reference gas price (EUR/MWh) from RDL
# 10/2022 and RDL 3/2023 (extension).
IBERIAN_CAP_START = pd.Timestamp("2022-06-15")
IBERIAN_CAP_END = pd.Timestamp("2023-12-31")  # inclusive
IBERIAN_CAP = {
    **{f"2022-{m:02d}": 40.0 for m in range(6, 13)},
    "2023-01": 45.0,
    "2023-02": 50.0,
    "2023-03": 55.0,
    "2023-04": 56.1,
    "2023-05": 57.2,
    "2023-06": 58.3,
    "2023-07": 59.4,
    "2023-08": 60.6,
    "2023-09": 61.7,
    "2023-10": 62.8,
    "2023-11": 63.9,
    "2023-12": 65.0,
}
PENCE_PER_THERM_TO_GBP_PER_MWH = 10 / 29.3071  # 1 therm = 29.3071 kWh
UKA_START = pd.Timestamp("2021-05-19")  # first UK ETS auction; GB uses the EU ETS price before
# One auction row in ICE report 278: date (year on the next line),
# allowances, sold, clearing price.
UKA_ROW = re.compile(
    r"(\d{2}-[A-Z][a-z]{2})-\s*"  # date without the year
    r"(\d{1,3}(?:,\d{3})*)\s*"  # allowances
    r"(\d{1,3}(?:,\d{3})*)\s+"  # sold
    r"£\s*([\d.]+)[^\n]*\n"  # clearing price, rest of the line
    r"(20\d\d)"  # year on the next line
)


def read_ttf(source):
    """Read and sort the TTF gas file."""
    df = pd.read_csv(source, encoding="utf-8-sig")
    dates = pd.to_datetime(df["Date"], format="%d/%m/%Y")
    return pd.Series(df["Price"].astype(float).values, index=dates).sort_index()


def _read_eua_file(path):
    """Read and clean one carbon price file."""
    raw = pd.read_excel(path, header=None)
    header_row = raw.index[raw.iloc[:, 1].astype(str).str.strip().eq("Date")][0]  # find header row
    df = pd.read_excel(path, header=header_row)
    df = df[pd.to_datetime(df["Date"], errors="coerce").notna()]
    df = df[df["Contract"] == "T3PA"]  # filter to only T3PA contracts
    if "Status" in df.columns:
        df = df[df["Status"] == "successful"]  # filter for successful auctions
    return df[["Date", "Auction Price €/tCO2"]]


def read_eua(source_dir):
    """Return the daily carbon price from all files."""
    frames = []
    for path in sorted(source_dir.glob("*-data.xls*")):
        # Extract year from the file name.
        year = int(re.search(r"report-(\d{4})-data", path.name).group(1))
        if year >= FIRST_EUA_YEAR:
            frames.append(_read_eua_file(path))
    df = pd.concat(frames)
    df["Date"] = pd.to_datetime(df["Date"]).dt.normalize()
    return df.groupby("Date")["Auction Price €/tCO2"].mean().sort_index()


def _read_mibgas_file(path):
    """Read one MIBGAS annual file (daily MIBGAS-ES Index, PVB).

    Sheet and column names change between years.
    """
    year = int(re.search(r"MIBGAS_Data_(\d{4})", path.name).group(1))
    sheet = "Indices" if year <= 2022 else "MIBGAS Indexes"
    df = pd.read_excel(path, sheet_name=sheet)
    if "Area" in df.columns:
        df = df[df["Area"] == "ES"]  # 2021-2022 files also contain Portuguese rows
    # "MIBGAS-ES Index" or "MIBGAS Index"
    col = next(c for c in df.columns if re.match(r"MIBGAS(-ES)? Index", c))
    s = pd.Series(df[col].astype(float).values, index=pd.to_datetime(df["Delivery day"]))
    return s[s.index.year == year]


def read_mibgas(source_dir):
    """Combine all MIBGAS annual files into one daily series."""
    s = pd.concat(_read_mibgas_file(p) for p in sorted(source_dir.glob("MIBGAS_Data_*.xlsx")))
    if s.index.duplicated().any():
        raise ValueError("MIBGAS: duplicate delivery days")
    return s.sort_index()


def read_nbp(source):
    """Read UK NBP gas, front-quarter futures (Investing.com).

    US date format; converted from pence/therm to GBP/MWh to EUR/MWh.
    """
    df = pd.read_csv(source, encoding="utf-8-sig")
    dates = pd.to_datetime(df["Date"], format="%m/%d/%Y")
    gbp = df["Price"].astype(float).values * PENCE_PER_THERM_TO_GBP_PER_MWH
    return pd.Series(to_eur(gbp, dates), index=dates).sort_index()


def read_coal(source):
    """Read API2 Rotterdam coal futures (Investing.com).

    US date format; converted from USD/t to EUR/t with the ECB rate of
    the same date.
    """
    df = pd.read_csv(source, encoding="utf-8-sig", thousands=",")
    dates = pd.to_datetime(df["Date"], format="%m/%d/%Y")
    return pd.Series(
        to_eur(df["Price"].astype(float).values, dates, "usd"), index=dates
    ).sort_index()


def read_uka(source):
    """Read UK ETS auction clearing prices (GBP/t).

    From ICE report 278 "UK Emissions Auctions", only available as PDF.
    """
    with pdfplumber.open(source) as pdf:
        lines = "\n".join(p.extract_text() for p in pdf.pages).split("\n")
    # Drop the browser's page header/footer, which can split a row's
    # date from its year at page breaks.
    lines = [
        line
        for line in lines
        if not line.startswith("https://www.ice.com/report")
        and not re.match(r"^\d{2}\.\d{2}\.\d{2}, \d{2}:\d{2}$", line)
    ]
    rows = UKA_ROW.findall("\n".join(lines))
    dates = pd.to_datetime([f"{d}-{y}" for d, _, _, _, y in rows], format="%d-%b-%Y")
    s = pd.Series([float(p) for _, _, _, p, _ in rows], index=dates).sort_index()
    if s.index.duplicated().any():
        raise ValueError("UKA: duplicate auction dates")
    return s


def read_carbon_gb(source):
    """Return the GB carbon price.

    EU ETS auctions (EUR) until the first UK ETS auction, then UK ETS
    auctions converted to EUR.
    """
    eua = daily_series("carbon_price")
    uka = read_uka(source)
    uka_eur = pd.Series(to_eur(uka.values, uka.index), index=uka.index)
    return pd.concat([eua[eua.index < UKA_START], uka_eur]).sort_index()


READERS = {
    "gas_ttf": read_ttf,
    "carbon_price": read_eua,
    "gas_mibgas": read_mibgas,
    "gas_nbp": read_nbp,
    "carbon_gb": read_carbon_gb,
    "coal_api2": read_coal,
}


def daily_series(key, rebuild=False):
    """Return the clean daily series of one external source.

    Built from the source on first use (or with rebuild) and saved.
    """
    ext = get_external(key)
    if ext["file"].exists() and not rebuild:
        return pd.read_csv(ext["file"], index_col=0, parse_dates=True).iloc[:, 0]
    s = READERS[key](ext["source"])  # apply read function depending on the source
    s.index.name = "date"
    s.name = key
    ext["file"].parent.mkdir(parents=True, exist_ok=True)
    s.to_csv(ext["file"])
    return s


def to_hours(daily, index, tz, name):
    """Map a daily price onto a zone's hours, lagged.

    Every hour gets the latest price dated at least PRICE_LAG_DAYS
    before its local date.
    """
    daily = daily.sort_index()
    # The price of day D applies from D + lag.
    daily.index = daily.index + pd.Timedelta(days=PRICE_LAG_DAYS)
    hour_dates = index.tz_convert(tz).tz_localize(None).normalize()  # local date of each hour
    needed = pd.DatetimeIndex(hour_dates.unique())
    if needed.min() < daily.index.min():
        raise ValueError(f"{name}: no price before {needed.min().date()}; source starts too late")
    combined = daily.reindex(daily.index.union(needed))
    source_date = pd.Series(combined.index, index=combined.index).where(combined.notna()).ffill()
    filled = combined.ffill().reindex(needed)  # carry last price forward
    age = (needed - pd.DatetimeIndex(source_date.reindex(needed))).days
    if age.max() > MAX_FILL_WARN_DAYS:  # warning if extending beyond warning boundary period
        worst = needed[age.argmax()].date()
        print(f"WARNING {name}: price carried forward {age.max()} days (up to {worst})")
    return pd.Series(filled.reindex(hour_dates).values, index=index, name=name)


def apply_iberian_cap(gas, tz):
    """Apply the Iberian gas cap to the hourly gas price.

    During the cap, gas plants bid as if gas cost at most the reference
    price of the delivery month. Applied after the lag: gas = min(lagged
    MIBGAS, cap of the hour's local month).
    """
    local = gas.index.tz_convert(tz).tz_localize(None)
    cap = pd.Series(
        local.to_period("M").astype(str).map(IBERIAN_CAP), index=gas.index, dtype=float
    )
    active = (local >= IBERIAN_CAP_START) & (local < IBERIAN_CAP_END + pd.Timedelta(days=1))
    capped = gas.where(gas <= cap, cap)
    return gas.where(~active, capped)


def external_for_zone(code, rebuild=False):
    """Return the hourly gas and carbon prices for one zone."""
    zone = get_zone(code)
    index = hourly_index(zone)
    index.name = schema.TIMESTAMP
    gas = to_hours(
        daily_series(zone["gas_series"], rebuild), index, zone["timezone"], schema.GAS_PRICE
    )
    if zone["gas_cap"] == "iberian":
        gas = apply_iberian_cap(gas, zone["timezone"])
    co2 = to_hours(
        daily_series(zone["co2_series"], rebuild), index, zone["timezone"], schema.CO2_PRICE
    )
    return pd.concat([gas, co2], axis=1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--zone", required=True)
    parser.add_argument(
        "--rebuild", action="store_true", help="rebuild daily files from the sources"
    )
    args = parser.parse_args()
    out = external_for_zone(args.zone, args.rebuild)
    print(out.head(3), "\n", out.shape)
    print(out.isna().sum().to_string())
