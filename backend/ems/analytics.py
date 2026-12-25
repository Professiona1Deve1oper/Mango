"""Per-instrument risk measures derived from live quotes."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from . import dates, pricing
from .domain import ZERO, AssetClass, Instrument, Quote, Side

RISK_FREE_RATE = 0.04


@dataclass(frozen=True)
class Analytics:
    # USD per unit of quantity
    exposure: Decimal
    dv01: Decimal = ZERO
    # The part of the exposure that moves like stocks: all of a share or a stock
    # index future, and delta times the shares for an option.
    stock_delta: Decimal = ZERO
    # Bonds
    yield_pct: float | None = None
    # Options, per share of the underlying
    implied_vol: float | None = None
    delta: float | None = None
    gamma: float | None = None
    vega: float | None = None
    theta: float | None = None


def years_to(expiry: date) -> float:
    return max((expiry - dates.trade_date()).days, 0.5) / 365


def settle_date(i: Instrument) -> date:
    today = dates.trade_date()
    match i.asset_class:
        case AssetClass.FX:
            return dates.add_settlement_days(today, 2)
        case AssetClass.REPO:
            return dates.next_settlement_day(today)
        case _:
            return dates.add_settlement_days(today, 1)


def accrued_per_100(i: Instrument) -> Decimal:
    """Accrued interest on a bond trading today, per 100 face."""
    return Decimal(pricing.accrued_interest(float(i.coupon), i.maturity, settle_date(i)))


def repo_year_fraction_left(i: Instrument) -> Decimal:
    today = dates.next_settlement_day(dates.trade_date())
    return Decimal(max((i.end_date - max(today, i.start_date)).days, 0)) / 360


def usd_rate(currency: str, quotes: Mapping[str, Quote]) -> Decimal | None:
    """USD per one unit of `currency`, or None without a quote."""
    if currency == "USD":
        return Decimal(1)
    if quote := quotes.get(f"{currency}/USD"):
        return quote.mid
    if quote := quotes.get(f"USD/{currency}"):
        return 1 / quote.mid
    return None


def yield_at(i: Instrument, price: Decimal) -> float:
    return pricing.bond_yield(float(i.coupon), i.maturity, settle_date(i), float(price))


def price_at_yield(i: Instrument, yield_pct: Decimal, side: Side) -> Decimal:
    """The tick price for a yield limit, rounded so it is never worse than asked."""
    price = pricing.bond_price(float(i.coupon), i.maturity, settle_date(i), float(yield_pct))
    # Drop float noise first, so a yield that sits on a tick stays on it.
    ticks = (Decimal(price) / i.tick).quantize(Decimal("0.000001"))
    rounding = ROUND_FLOOR if side is Side.BUY else ROUND_CEILING
    return ticks.to_integral_value(rounding) * i.tick


def analyse(i: Instrument, quotes: Mapping[str, Quote]) -> Analytics | None:
    """None when a quote this instrument depends on is missing."""
    quote = quotes.get(i.symbol)
    fx = usd_rate(i.currency, quotes)
    if quote is None or fx is None:
        return None

    match i.asset_class:
        case AssetClass.OPTION:
            underlying = quotes.get(i.underlying)
            if underlying is None:
                return None
            terms = (i.right, float(underlying.mid), float(i.strike), years_to(i.expiry),
                     RISK_FREE_RATE)  # fmt: skip
            vol = pricing.implied_vol(*terms, float(quote.mid))
            value = pricing.option_value(*terms, vol)
            return Analytics(
                # The full underlying value, not the premium: a short option can
                # lose far more than the premium received.
                exposure=underlying.mid * i.multiplier * fx,
                stock_delta=underlying.mid * i.multiplier * fx * Decimal(value.delta),
                implied_vol=vol * 100,
                delta=value.delta,
                gamma=value.gamma,
                vega=value.vega,
                theta=value.theta,
            )
        case AssetClass.BOND if settle_date(i) >= i.maturity:
            return Analytics(exposure=quote.mid * i.multiplier * fx)  # about to be repaid
        case AssetClass.BOND:
            yield_pct = yield_at(i, quote.mid)
            dv01 = pricing.bond_dv01(float(i.coupon), i.maturity, settle_date(i), yield_pct)
            return Analytics(
                exposure=quote.mid * i.multiplier * fx,
                dv01=Decimal(dv01) * i.multiplier * fx,
                yield_pct=yield_pct,
            )
        case AssetClass.REPO:
            # Borrowing at a fixed rate gains when rates rise.
            return Analytics(exposure=fx, dv01=-repo_year_fraction_left(i) / 10_000)
        case _:
            exposure = quote.mid * i.multiplier * fx
            is_stock = i.asset_class is AssetClass.EQUITY or i.symbol.startswith("ES")
            return Analytics(
                exposure=exposure,
                dv01=i.fixed_dv01 or ZERO,
                stock_delta=exposure if is_stock else ZERO,
            )
