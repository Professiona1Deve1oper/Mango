"""What everything held on one stock would make or lose from here, for a range of
prices on some later day."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date

from . import analytics as an
from . import dates, pricing
from .domain import AssetClass, Instrument, Quote
from .positions import Position

STEPS = 60
LEAST_RANGE = 0.15  # how far to look on each side, as a share of the price


@dataclass(frozen=True)
class Point:
    price: float
    now: float  # the result if the price jumped there at once, in USD
    later: float  # or was there on the chosen day


@dataclass(frozen=True)
class WhatIf:
    spot: float
    last_expiry: date | None
    points: list[Point]  # by rising price


def _worth(i: Instrument, spot: float, on: date, vol: float) -> float:
    """Per share. An option that has expired by then counts as if the price had
    been the same on its last day."""
    if i.asset_class is AssetClass.EQUITY:
        return spot
    strike = float(i.strike)
    if on <= dates.trade_date():
        years = an.years_to(i.expiry)  # as its price now is explained, even on its last day
    elif on < i.expiry:
        years = (i.expiry - on).days / 365
    else:
        return max(spot - strike if i.right == "C" else strike - spot, 0)
    return pricing.option_value(i.right, spot, strike, years, an.RISK_FREE_RATE, vol).price


def what_if(
    stock: str,
    positions: Iterable[Position],
    quotes: Mapping[str, Quote],
    analytics: Mapping[str, an.Analytics],
    on: date,
    volatility_points: float = 0,
) -> WhatIf | None:
    """`volatility_points` is added to every option's implied volatility, in both
    results. None if nothing is held, or there are no prices."""
    held = [
        p for p in positions
        if p.quantity
        and stock in (p.instrument.symbol, p.instrument.underlying)
        and p.instrument.symbol in analytics
    ]  # fmt: skip
    if not held or stock not in quotes:
        return None
    spot = float(quotes[stock].mid)
    strikes = {float(p.instrument.strike) for p in held if p.instrument.strike}
    away = max([LEAST_RANGE, *(abs(s / spot - 1) * 1.3 for s in strikes)])
    low, high = spot * max(1 - away, 0.01), spot * (1 + away)
    prices = {low + (high - low) * n / STEPS for n in range(STEPS + 1)}
    today = dates.trade_date()

    def result(price: float, day: date) -> float:
        total = 0.0
        for p in held:
            i = p.instrument
            vol = max((analytics[i.symbol].implied_vol or 0) + volatility_points, 1) / 100
            change = _worth(i, price, day, vol) - float(quotes[i.symbol].mid)
            total += float(p.quantity * i.multiplier) * change
        return total

    return WhatIf(
        spot,
        max((p.instrument.expiry for p in held if p.instrument.expiry), default=None),
        # The strikes too, as the line bends there at expiry.
        [Point(x, result(x, today), result(x, on)) for x in sorted(prices | strikes | {spot})],
    )
