"""Pre-trade risk checks. Every order passes through `check` before routing."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal

from .analytics import Analytics
from .domain import AssetClass, Instrument, Order, OrderType, Quote, Side, now


@dataclass(frozen=True)
class AssetLimits:
    max_order_usd: Decimal
    max_position_usd: Decimal
    # How far through the market a limit price may be, in percent.
    collar_pct: Decimal


def _limits(order_millions: str, position_millions: str, collar: str) -> AssetLimits:
    million = Decimal(1_000_000)
    return AssetLimits(
        Decimal(order_millions) * million, Decimal(position_millions) * million, Decimal(collar)
    )


@dataclass(frozen=True)
class RiskLimits:
    by_asset: Mapping[AssetClass, AssetLimits] = field(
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
    max_gross_usd: Decimal = Decimal(100_000_000)
    # Sum of absolute DV01s, repo included.
    max_gross_dv01: Decimal = Decimal(75_000)
    max_quote_age_seconds: float = 10


# The largest position each instrument could reach if its open orders filled.
WorstCase = Mapping[str, Decimal]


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
        through = (order.limit_price - touch) * order.side.sign / touch * 100
        if through > asset.collar_pct:
            return f"Limit is {through:.1f}% through the market (max {asset.collar_pct}%)"

    order_usd = order.quantity * values.exposure
    if order_usd > asset.max_order_usd:
        return f"Order value {_usd(order_usd)} is over the {_usd(asset.max_order_usd)} limit"

    position_usd = after[symbol] * values.exposure
    if after[symbol] > before.get(symbol, 0) and position_usd > asset.max_position_usd:
        return (
            f"Position could reach {_usd(position_usd)}, "
            f"over the {_usd(asset.max_position_usd)} limit"
        )

    def total(positions: WorstCase, measure: Callable[[str], Decimal]) -> Decimal:
        return sum((qty * measure(s) for s, qty in positions.items()), Decimal(0))

    def gross(s: str) -> Decimal:
        is_repo = instruments[s].asset_class is AssetClass.REPO
        return Decimal(0) if is_repo else analytics[s].exposure

    def dv01(s: str) -> Decimal:
        return abs(analytics[s].dv01)

    for name, measure, limit in (
        ("Gross exposure", gross, limits.max_gross_usd),
        ("Gross DV01", dv01, limits.max_gross_dv01),
    ):
        reached = total(after, measure)
        if reached > limit and reached > total(before, measure):
            return f"{name} could reach {_usd(reached)}, over the {_usd(limit)} limit"
    return None
