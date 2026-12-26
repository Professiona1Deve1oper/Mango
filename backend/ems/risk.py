"""Pre-trade risk checks. Every order passes through `check` before routing."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Annotated

from pydantic import AfterValidator, Field, TypeAdapter

from .analytics import Analytics
from .domain import AssetClass, Instrument, Order, OrderType, Quote, Side, now


Limit = Annotated[Decimal, Field(ge=0, max_digits=20)]


@dataclass(frozen=True)
class AssetLimits:
    max_order_usd: Limit
    max_position_usd: Limit
    # How far through the market a limit price may be, in percent.
    collar_pct: Limit


def _limits(order_millions: str, position_millions: str, collar: str) -> AssetLimits:
    million = Decimal(1_000_000)
    return AssetLimits(
        Decimal(order_millions) * million, Decimal(position_millions) * million, Decimal(collar)
    )


def _complete(by_asset: dict[AssetClass, AssetLimits]) -> dict[AssetClass, AssetLimits]:
    if missing := set(AssetClass) - by_asset.keys():
        raise ValueError(f"No limits given for {', '.join(sorted(missing))}")
    return by_asset


@dataclass(frozen=True)
class RiskLimits:
    by_asset: Annotated[dict[AssetClass, AssetLimits], AfterValidator(_complete)] = field(
        default_factory=lambda: {
            AssetClass.EQUITY: _limits("1", "3", "5"),
            AssetClass.OPTION: _limits("2", "5", "50"),
            AssetClass.FUTURE: _limits("5", "15", "5"),
            AssetClass.YIELD: _limits("1", "3", "5"),
            AssetClass.BOND: _limits("25", "50", "2"),
            AssetClass.REPO: _limits("100", "250", "10"),
            AssetClass.FX: _limits("10", "25", "2"),
        }
    )
    # Across everything except repo, which is secured funding, not market exposure.
    max_gross_usd: Limit = Decimal(100_000_000)
    # Sum of absolute DV01s, repo included.
    max_gross_dv01: Limit = Decimal(75_000)
    # Once a day's loss reaches this, only orders that close positions go through.
    max_daily_loss_usd: Annotated[Decimal, Field(gt=0, max_digits=20)] = Decimal(500_000)
    max_quote_age_seconds: Annotated[float, Field(gt=0, le=3600)] = 10


limits_json = TypeAdapter(RiskLimits)


# The largest position each instrument could reach if its open orders filled.
WorstCase = Mapping[str, Decimal]


@dataclass(frozen=True)
class Reach:
    """How far a position could go each way if its open orders filled.

    Signed, so a short position with nothing being bought has a negative `most`.
    """

    least: Decimal
    most: Decimal


def opens(side: Side, before: Reach, after: Reach) -> bool:
    """Whether an order on this side could add to a position, or start one."""
    if side is Side.BUY:
        return after.most > max(before.most, 0)
    return after.least < min(before.least, 0)


def largest(reach: Mapping[str, Reach]) -> dict[str, Decimal]:
    sizes = {s: max(r.most, -r.least) for s, r in reach.items()}
    return {s: size for s, size in sizes.items() if size}


@dataclass(frozen=True)
class AssetUsage:
    """The largest position in an asset class, counting open orders."""

    symbol: str
    usd: Decimal


@dataclass(frozen=True)
class Usage:
    gross_usd: Decimal
    gross_dv01: Decimal
    by_asset: dict[AssetClass, AssetUsage]


def usage(
    positions: WorstCase,
    analytics: Mapping[str, Analytics],
    instruments: Mapping[str, Instrument],
) -> Usage:
    gross = dv01 = Decimal(0)
    largest: dict[AssetClass, AssetUsage] = {}
    for symbol, quantity in positions.items():
        asset = instruments[symbol].asset_class
        usd = quantity * analytics[symbol].exposure
        dv01 += quantity * abs(analytics[symbol].dv01)
        if asset is not AssetClass.REPO:
            gross += usd
        if asset not in largest or usd > largest[asset].usd:
            largest[asset] = AssetUsage(symbol, usd)
    return Usage(gross, dv01, largest)


def _usd(value: Decimal) -> str:
    return f"${value:,.0f}"


def check(
    order: Order,
    instrument: Instrument,
    limits: RiskLimits,
    quotes: Mapping[str, Quote],
    analytics: Mapping[str, Analytics],
    instruments: Mapping[str, Instrument],
    before: WorstCase,
    after: WorstCase,
) -> str | None:
    """The reason to reject the order, or None if it passes.

    `before` and `after` are worst-case positions without and with this order.
    Position-style limits only reject orders that increase the measure, so
    reducing a position that is already over a limit is always allowed.
    """
    symbol = order.symbol
    quote, values = quotes.get(symbol), analytics.get(symbol)
    if quote is None or values is None:
        return "No market data"
    if (now() - quote.ts).total_seconds() > limits.max_quote_age_seconds:
        return "Market data is stale"

    asset = limits.by_asset[instrument.asset_class]
    if order.type is OrderType.LIMIT:
        touch = quote.ask if order.side is Side.BUY else quote.bid
        # An option may have no bid, and nothing sells through that.
        through = (order.limit_price - touch) * order.side.sign / touch * 100 if touch else 0
        if through > asset.collar_pct:
            return f"Limit is {through:.1f}% through the market (max {asset.collar_pct}%)"

    order_usd = order.quantity * values.exposure
    if order_usd > asset.max_order_usd:
        return f"Order value {_usd(order_usd)} is over the {_usd(asset.max_order_usd)} limit"

    size = after.get(symbol, 0)  # none if this closes it for certain
    position_usd = size * values.exposure
    if size > before.get(symbol, 0) and position_usd > asset.max_position_usd:
        return (
            f"Position could reach {_usd(position_usd)}, "
            f"over the {_usd(asset.max_position_usd)} limit"
        )

    was = usage(before, analytics, instruments)
    would_be = usage(after, analytics, instruments)
    for name, previous, reached, limit in (
        ("Gross exposure", was.gross_usd, would_be.gross_usd, limits.max_gross_usd),
        ("Gross DV01", was.gross_dv01, would_be.gross_dv01, limits.max_gross_dv01),
    ):
        if reached > limit and reached > previous:
            return f"{name} could reach {_usd(reached)}, over the {_usd(limit)} limit"
    return None
