"""Pricing maths: Treasury price/yield and Black-Scholes options.

Floats are used here because these are model values. Anything that becomes an
order price is rounded back to a Decimal tick by the caller.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from functools import lru_cache

from .dates import add_months


PRECISION = 1e-10


def _solve(f: Callable[[float], float], target: float, low: float, high: float) -> float:
    """Where a monotonic f reaches the target, or the nearer bound if it does not.

    Each round tries where a straight line between the ends would cross, then
    halves what is left, so it is quick on smooth curves and safe on others.
    """
    at_low, at_high = f(low) - target, f(high) - target
    if at_low * at_high >= 0:
        return low if abs(at_low) <= abs(at_high) else high
    while high - low > PRECISION:
        crossing = low - at_low * (high - low) / (at_high - at_low)
        # Just to each side of it, as that usually brings both ends close.
        nudge = max((high - low) * 1e-3, PRECISION / 2)
        for x in (crossing - nudge, crossing + nudge, None):
            x = (low + high) / 2 if x is None else x
            if not low < x < high:
                continue
            at_x = f(x) - target
            if at_x == 0:
                return x
            if (at_x < 0) == (at_low < 0):
                low, at_low = x, at_x
            else:
                high, at_high = x, at_x
    return (low + high) / 2


# --- Bonds: semi-annual coupons, actual/actual, quoted per 100 face ---


@lru_cache(maxsize=1024)
def _coupon_schedule(maturity: date, settle: date) -> tuple[int, float]:
    """Coupons left, and the fraction of the current period still to run."""
    if settle >= maturity:
        raise ValueError("Bond has matured")
    count = 1
    while add_months(maturity, -6 * count) > settle:
        count += 1
    previous = add_months(maturity, -6 * count)
    following = add_months(maturity, -6 * (count - 1))
    return count, (following - settle).days / (following - previous).days


def coupon_dates(maturity: date, after: date, until: date) -> list[date]:
    """Coupon dates later than `after`, up to and including `until`."""
    found, count = [], 0
    while (d := add_months(maturity, -6 * count)) > after:
        if d <= until:
            found.append(d)
        count += 1
    return found[::-1]


def accrued_interest(coupon_pct: float, maturity: date, settle: date) -> float:
    _, fraction = _coupon_schedule(maturity, settle)
    return coupon_pct / 2 * (1 - fraction)


def bond_price(coupon_pct: float, maturity: date, settle: date, yield_pct: float) -> float:
    """Clean price from a yield to maturity."""
    count, fraction = _coupon_schedule(maturity, settle)
    discount = 1 / (1 + yield_pct / 200)
    dirty = sum(coupon_pct / 2 * discount ** (fraction + k) for k in range(count))
    dirty += 100 * discount ** (fraction + count - 1)
    return dirty - coupon_pct / 2 * (1 - fraction)


def bond_yield(coupon_pct: float, maturity: date, settle: date, price: float) -> float:
    """Yield to maturity from a clean price."""
    return _solve(lambda y: bond_price(coupon_pct, maturity, settle, y), price, -10, 100)


def bond_dv01(coupon_pct: float, maturity: date, settle: date, yield_pct: float) -> float:
    """Price gain per 100 face when the yield falls by 1bp."""
    up = bond_price(coupon_pct, maturity, settle, yield_pct + 0.005)
    down = bond_price(coupon_pct, maturity, settle, yield_pct - 0.005)
    return down - up


# --- Options: Black-Scholes, European exercise, no dividends ---


@dataclass(frozen=True)
class OptionValue:
    price: float
    delta: float
    gamma: float
    vega: float  # per volatility point
    theta: float  # per calendar day


def _cdf(x: float) -> float:
    return math.erfc(-x / math.sqrt(2)) / 2


def option_value(
    right: str, spot: float, strike: float, years: float, rate: float, vol: float
) -> OptionValue:
    root = math.sqrt(years)
    d1 = (math.log(spot / strike) + (rate + vol * vol / 2) * years) / (vol * root)
    d2 = d1 - vol * root
    density = math.exp(-d1 * d1 / 2) / math.sqrt(2 * math.pi)
    present_strike = strike * math.exp(-rate * years)
    sign = 1 if right == "C" else -1
    return OptionValue(
        price=sign * (spot * _cdf(sign * d1) - present_strike * _cdf(sign * d2)),
        delta=sign * _cdf(sign * d1),
        gamma=density / (spot * vol * root),
        vega=spot * density * root / 100,
        theta=(
            -spot * density * vol / (2 * root) - sign * rate * present_strike * _cdf(sign * d2)
        )
        / 365,
    )


def implied_vol(
    right: str, spot: float, strike: float, years: float, rate: float, price: float
) -> float:
    return _solve(lambda v: option_value(right, spot, strike, years, rate, v).price, price, 0.01, 5)
