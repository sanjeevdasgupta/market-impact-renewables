"""Add calendar, daylight and penetration columns to a zone's table.

Run from the repo root:

    uv run python -m data_pipeline.features --zone DE_LU
"""

import argparse
import datetime as dt
from zoneinfo import ZoneInfo

import holidays
import pandas as pd
from astral import Observer
from astral.sun import daylight, elevation

from data_pipeline import schema
from zone_settings import get_zone

HOLIDAY_COUNTRY = {
    "DE_LU": "DE",
    "FR": "FR",
    "DK_1": "DK",
    "PL": "PL",
    "ES": "ES",
    "FI": "FI",
    "GB": "GB",
}
GB_SUBDIVISIONS = ["ENG", "NIR", "SCT", "WLS"]  # combined UK set = union of the four


def calendar_features(index, tz):
    """Return hour, day of week, month and year in local time.

    Monday is day 0.
    """
    local = index.tz_convert(tz)
    return pd.DataFrame(
        {
            schema.HOUR: local.hour,
            schema.DAY_OF_WEEK: local.dayofweek,
            schema.MONTH: local.month,
            schema.YEAR: local.year,
        },
        index=index,
    )


def _daylight_length(observer, date, tz):
    """Return the hours from sunrise to sunset on one date.

    24 or 0 where the sun never sets or never rises.
    """
    try:
        start, end = daylight(observer, date, tzinfo=tz)
        return (end - start).total_seconds() / 3600
    except ValueError:  # polar day or polar night (e.g. northern Norway)
        noon = dt.datetime.combine(date, dt.time(12), tzinfo=tz)
        return 24.0 if elevation(observer, noon) > 0 else 0.0


def daylight_hours(index, zone):
    """Return the daylight hours of each hour's local date."""
    tz = ZoneInfo(zone["timezone"])
    loc = zone["daylight_location"]
    observer = Observer(latitude=loc["lat"], longitude=loc["lon"])
    local_dates = index.tz_convert(zone["timezone"]).date
    # Once per date.
    per_date = {d: _daylight_length(observer, d, tz) for d in sorted(set(local_dates))}
    return pd.Series([per_date[d] for d in local_dates], index=index, name=schema.DAYLIGHT_HOURS)


def sun_up(index, zone):
    """Return 1 if the sun is above the horizon, else 0.

    Checked at the middle of the hour at the zone's daylight location.
    Used to select daylight hours for the solar model (solar forecasts
    can be above 0 at night, e.g. ES).
    """
    loc = zone["daylight_location"]
    observer = Observer(latitude=loc["lat"], longitude=loc["lon"])
    mid = index + pd.Timedelta(minutes=30)
    up = [elevation(observer, t.to_pydatetime()) > 0 for t in mid]
    return pd.Series(up, index=index, name=schema.SUN_UP).astype(int)


def penetration(df):
    """Return wind and solar penetration from the forecasts."""
    return pd.DataFrame(
        {
            schema.WIND_PENETRATION: df[schema.WIND_FORECAST] / df[schema.LOAD_FORECAST] * 100,
            schema.SOLAR_PENETRATION: df[schema.SOLAR_FORECAST] / df[schema.LOAD_FORECAST] * 100,
        },
        index=df.index,
    )


def holiday_dates(code, years):
    """Return the public holiday dates of a zone.

    National holidays only; for GB the union over the four nations.
    """
    country = HOLIDAY_COUNTRY[code]
    if country == "GB":
        dates = set()
        for sub in GB_SUBDIVISIONS:
            dates |= set(holidays.country_holidays("GB", subdiv=sub, years=years))
        return dates
    return set(holidays.country_holidays(country, years=years))


def holiday_flag(index, code, tz):
    """Return 1 for every hour whose local date is a public holiday."""
    local_dates = index.tz_convert(tz).date
    dates = holiday_dates(code, sorted({d.year for d in local_dates}))
    return pd.Series([d in dates for d in local_dates], index=index, name=schema.HOLIDAY).astype(
        int
    )


def ramps(df):
    """Return the change in each forecast from the previous hour.

    NaN where the previous hour is missing.
    """
    cols = {
        schema.LOAD_FORECAST: schema.LOAD_RAMP,
        schema.WIND_FORECAST: schema.WIND_RAMP,
        schema.SOLAR_FORECAST: schema.SOLAR_RAMP,
    }
    # Regular hourly grid, so diff() is always "minus the previous hour"
    full = df[list(cols)].asfreq("h")
    return full.diff().reindex(df.index).rename(columns=cols)


def add_features(df, code):
    """Add calendar, daylight and penetration columns."""
    zone = get_zone(code)
    return pd.concat(
        [
            df,
            penetration(df),
            calendar_features(df.index, zone["timezone"]),
            daylight_hours(df.index, zone),
            sun_up(df.index, zone),
        ],
        axis=1,
    )


if __name__ == "__main__":
    from data_pipeline.clean import clean_zone

    parser = argparse.ArgumentParser()
    parser.add_argument("--zone", required=True)
    args = parser.parse_args()
    out = add_features(clean_zone(args.zone), args.zone)
    cols = [schema.WIND_PENETRATION, schema.SOLAR_PENETRATION, schema.DAYLIGHT_HOURS]
    print(out[cols].describe().round(2))
    print(out.iloc[:3, -7:])
