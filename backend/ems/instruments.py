"""The tradable universe.

Expiries, maturities and repo dates are derived from the trade date, so the
catalogue never goes stale. Symbols carry their dates, because a position can
outlive the day its instrument was listed. Contract terms follow the real products, but the
list is a demonstration set, not reference data.
"""

import itertools
from collections.abc import Mapping
from datetime import date, timedelta
from decimal import Decimal as D

from .dates import (
    add_months,
    add_settlement_days,
    add_trading_days,
    last_trading_day,
    next_settlement_day,
    roll_back,
    third_friday,
)
from .domain import AssetClass, Instrument

MONTH_CODES = "FGHJKMNQUVXZ"

# Starting levels for the simulated market. Illustrative, not real prices.
STOCKS = {
    "AAPL": ("Apple", 230.0),
    "AMZN": ("Amazon", 220.0),
    "GOOGL": ("Alphabet", 190.0),
    "JPM": ("JPMorgan Chase", 250.0),
    "META": ("Meta Platforms", 620.0),
    "MSFT": ("Microsoft", 430.0),
    "NVDA": ("Nvidia", 140.0),
    "TSLA": ("Tesla", 350.0),
    "XOM": ("Exxon Mobil", 110.0),
    "IWM": ("Russell 2000 ETF", 225.0),
    "QQQ": ("Nasdaq-100 ETF", 520.0),
    "SPY": ("S&P 500 ETF", 600.0),
}
START_PRICES = {
    **{symbol: price for symbol, (_, price) in STOCKS.items()},
    "CL": 70.0,
    "EUR/USD": 1.08,
    "GBP/USD": 1.27,
    "USD/JPY": 150.0,
}
START_YIELDS = {2: 3.50, 5: 3.65, 10: 4.05, 30: 4.65}
OPTION_STRIKE_STEP = {"AAPL": 5, "NVDA": 5, "TSLA": 10, "QQQ": 10, "SPY": 10}
STRIKES_EACH_SIDE = 2
OPTION_EXPIRIES = 2
FUTURE_EXPIRIES = 2
FUTURE_MIN_DAYS = 5


def _code(root: str, year: int, month: int) -> str:
    return f"{root}{MONTH_CODES[month - 1]}{year % 10}"


def _months_from(today: date, count: int) -> list[tuple[int, int]]:
    first = today.replace(day=1)
    return [((m := add_months(first, i)).year, m.month) for i in range(count)]


def _crude_last_trade(year: int, month: int) -> date:
    """Three trading days before the 25th of the month before delivery."""
    return add_trading_days(roll_back(add_months(date(year, month, 25), -1)), -3)


def _next_contracts(today: date, root: str, months: str, last_trade):
    """The first ones with enough days left to trade, so that there is one to roll into."""
    found = []
    for year, month in _months_from(today, 15):
        if MONTH_CODES[month - 1] in months:
            expiry = last_trade(year, month)
            if (expiry - today).days >= FUTURE_MIN_DAYS:
                found.append((_code(root, year, month), expiry))
    return found[:FUTURE_EXPIRIES]


def build_catalog(
    today: date, prices: Mapping[str, float] = START_PRICES
) -> dict[str, Instrument]:
    """What can be traded today. Option strikes are centred on `prices`."""
    items: list[Instrument] = []

    for symbol, (name, _) in STOCKS.items():
        items.append(
            Instrument(symbol, name, AssetClass.EQUITY, D("0.01"), D(1), D(1), "shares")
        )

    monthly = (third_friday(y, m) for y, m in _months_from(today, 5))
    expiries = [e for e in monthly if (e - today).days >= 14][:OPTION_EXPIRIES]
    for (underlying, step), expiry in itertools.product(OPTION_STRIKE_STEP.items(), expiries):
        middle = round(prices[underlying] / step)
        for n in range(-STRIKES_EACH_SIDE, STRIKES_EACH_SIDE + 1):
            strike = max(middle + n, 1) * step
            for right, word in (("C", "call"), ("P", "put")):
                items.append(
                    Instrument(
                        f"{underlying} {expiry:%y%m%d} {strike}{right}",
                        f"{underlying} {strike} {word}, {expiry:%d %b %Y}",
                        AssetClass.OPTION,
                        D("0.01"),
                        D(1),
                        D(100),
                        "contracts",
                        expiry=expiry,
                        underlying=underlying,
                        strike=D(strike),
                        right=right,
                    )
                )

    quarterly = "HMUZ"
    for symbol, expiry in _next_contracts(today, "ES", quarterly, third_friday):
        items.append(
            Instrument(symbol, "E-mini S&P 500", AssetClass.FUTURE, D("0.25"), D(1), D(50),
                       "contracts", expiry=expiry)
        )
    for symbol, expiry in _next_contracts(today, "CL", MONTH_CODES, _crude_last_trade):
        items.append(
            Instrument(symbol, "WTI crude oil", AssetClass.FUTURE, D("0.01"), D(1), D(1000),
                       "contracts", expiry=expiry)
        )
    for symbol, expiry in _next_contracts(
        today, "ZN", quarterly, lambda y, m: add_trading_days(last_trading_day(y, m), -7)
    ):
        items.append(
            Instrument(symbol, "10-year T-note", AssetClass.FUTURE, D("0.015625"), D(1), D(1000),
                       "contracts", expiry=expiry, fixed_dv01=D(65))
        )
    for symbol, expiry in _next_contracts(today, "10Y", MONTH_CODES, last_trading_day):
        items.append(
            Instrument(symbol, "Micro 10-year yield", AssetClass.YIELD, D("0.001"), D(1), D(1000),
                       "contracts", expiry=expiry, fixed_dv01=D(-10))
        )

    # Treasuries, dated from the latest mid-quarter refunding date.
    issued = next(
        d for i in range(4) if (d := add_months(today.replace(day=15), -i)).month % 3 == 2
        and d <= today
    )
    for years, level in START_YIELDS.items():
        coupon = D(round(level * 8)) / 8
        maturity = add_months(issued, years * 12)
        items.append(
            Instrument(
                f"UST {years}Y {maturity:%b%y}",
                f"{years}-year Treasury, {coupon.normalize():f}% {maturity:%b %Y}",
                AssetClass.BOND,
                D("0.00390625") if years <= 5 else D("0.015625"),
                D(1000),
                D("0.01"),
                "face USD",
                coupon=coupon,
                maturity=maturity,
                tenor_years=years,
            )
        )

    start = next_settlement_day(today)
    terms = (
        ("GC O/N", "Overnight", add_settlement_days(start, 1), "Any US Treasury"),
        ("GC 1W", "1 week", next_settlement_day(start + timedelta(days=7)), "Any US Treasury"),
        ("GC 1M", "1 month", next_settlement_day(add_months(start, 1)), "Any US Treasury"),
        ("10Y O/N", "Overnight", add_settlement_days(start, 1), "UST 10Y only"),
    )
    for symbol, term, end, collateral in terms:
        days = (end - start).days
        items.append(
            Instrument(
                f"REPO {symbol} {start:%d%b%y}",
                f"{term} repo, {collateral}",
                AssetClass.REPO,
                D("0.005"),
                D(1_000_000),
                D(days) / 36000,  # rate in percent, actual/360
                "cash USD",
                start_date=start,
                end_date=end,
                collateral=collateral,
                haircut_pct=D(2),
            )
        )

    for symbol, name, tick in (
        ("EUR/USD", "Euro", "0.00001"),
        ("GBP/USD", "British pound", "0.00001"),
        ("USD/JPY", "Japanese yen", "0.001"),
    ):
        base, currency = symbol.split("/")
        items.append(
            Instrument(symbol, name, AssetClass.FX, D(tick), D(1000), D(1), base, currency)
        )

    return {i.symbol: i for i in items}
