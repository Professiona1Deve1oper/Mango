"""Trading dates and the US holiday calendar.

Trading days follow the New York Stock Exchange. Settlement days also skip
Columbus Day and Veterans Day, when stocks trade but banks are closed.
One-off closures and early closes are not covered.
"""

import calendar
from datetime import date, datetime, timedelta
from functools import cache
from zoneinfo import ZoneInfo

from .clock import now

NEW_YORK = ZoneInfo("America/New_York")
MONDAY, THURSDAY, FRIDAY = 0, 3, 4


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def _easter(year: int) -> date:
    """The anonymous Gregorian algorithm."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    el = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * el) // 451
    month, day = divmod(h + el - 7 * m + 114, 31)
    return date(year, month, day + 1)


def _observed(d: date) -> date:
    return d + timedelta(days={5: -1, 6: 1}.get(d.weekday(), 0))


@cache
def market_holidays(year: int) -> frozenset[date]:
    last_may_monday = _nth_weekday(year, 6, MONDAY, 1) - timedelta(days=7)
    days = {
        _nth_weekday(year, 1, MONDAY, 3),  # Martin Luther King Jr. Day
        _nth_weekday(year, 2, MONDAY, 3),  # Washington's Birthday
        _easter(year) - timedelta(days=2),  # Good Friday
        last_may_monday,  # Memorial Day
        _observed(date(year, 6, 19)),  # Juneteenth
        _observed(date(year, 7, 4)),  # Independence Day
        _nth_weekday(year, 9, MONDAY, 1),  # Labor Day
        _nth_weekday(year, 11, THURSDAY, 4),  # Thanksgiving
        _observed(date(year, 12, 25)),  # Christmas
    }
    new_year = date(year, 1, 1)
    if new_year.weekday() != 5:  # a Saturday New Year's Day is not made up
        days.add(_observed(new_year))
    return frozenset(days)


@cache
def bank_only_holidays(year: int) -> frozenset[date]:
    veterans = date(year, 11, 11)
    if veterans.weekday() == 6:
        veterans += timedelta(days=1)
    return frozenset({_nth_weekday(year, 10, MONDAY, 2), veterans})


def is_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d not in market_holidays(d.year)


def is_settlement_day(d: date) -> bool:
    return is_trading_day(d) and d not in bank_only_holidays(d.year)


def roll_back(d: date) -> date:
    while not is_trading_day(d):
        d -= timedelta(days=1)
    return d


def trade_date() -> date:
    """Today in New York, or the next trading day when the market is closed."""
    return trade_date_at(now())


def trade_date_at(moment: datetime) -> date:
    d = moment.astimezone(NEW_YORK).date()
    while not is_trading_day(d):
        d += timedelta(days=1)
    return d


def add_trading_days(d: date, n: int) -> date:
    step = timedelta(days=1 if n >= 0 else -1)
    for _ in range(abs(n)):
        d += step
        while not is_trading_day(d):
            d += step
    return d


def next_settlement_day(d: date) -> date:
    """`d` itself, if money can move that day."""
    while not is_settlement_day(d):
        d += timedelta(days=1)
    return d


def add_settlement_days(d: date, n: int) -> date:
    for _ in range(n):
        d = next_settlement_day(d + timedelta(days=1))
    return d


def add_months(d: date, n: int) -> date:
    month_index = d.year * 12 + d.month - 1 + n
    year, month = divmod(month_index, 12)
    month += 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def third_friday(year: int, month: int) -> date:
    """The standard monthly expiry: moved to Thursday if the Friday is a holiday."""
    return roll_back(_nth_weekday(year, month, FRIDAY, 3))


def last_trading_day(year: int, month: int) -> date:
    return roll_back(date(year, month, calendar.monthrange(year, month)[1]))
