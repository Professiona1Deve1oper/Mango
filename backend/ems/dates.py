"""Trading dates. Weekends are skipped; exchange holidays are not modelled."""

import calendar
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")


def is_business_day(d: date) -> bool:
    return d.weekday() < 5


def roll_forward(d: date) -> date:
    while not is_business_day(d):
        d += timedelta(days=1)
    return d


def roll_back(d: date) -> date:
    while not is_business_day(d):
        d -= timedelta(days=1)
    return d


def trade_date() -> date:
    """Today in New York, or the next weekday at the weekend."""
    return roll_forward(datetime.now(NEW_YORK).date())


def add_business_days(d: date, n: int) -> date:
    step = timedelta(days=1 if n >= 0 else -1)
    for _ in range(abs(n)):
        d += step
        while not is_business_day(d):
            d += step
    return d


def add_months(d: date, n: int) -> date:
    month_index = d.year * 12 + d.month - 1 + n
    year, month = divmod(month_index, 12)
    month += 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def third_friday(year: int, month: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(4 - first.weekday()) % 7 + 14)


def last_business_day(year: int, month: int) -> date:
    return roll_back(date(year, month, calendar.monthrange(year, month)[1]))
