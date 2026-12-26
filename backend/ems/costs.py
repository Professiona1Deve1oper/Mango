"""What trading has cost: the difference between the mid price when each order was
entered and what it filled at, and fees."""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal

from .domain import DEALER_VENUE, ZERO, AssetClass, Fill, Instrument, Order, OrderType

SENT = {
    OrderType.MARKET: "Market orders",
    OrderType.LIMIT: "Limit orders",
    OrderType.STOP: "Stop orders",
}
BY_ALGORITHM = "By an algorithm"
FROM_DEALERS = "Quotes from dealers"


@dataclass
class CostGroup:
    """Everything in USD. Orders that never filled are left out."""

    by: str
    name: str
    orders: int = 0
    traded: Decimal = ZERO
    slippage: Decimal = ZERO  # negative when fills were better than the mid price
    fees: Decimal = ZERO


def _value(f: Fill, i: Instrument) -> Decimal:
    """The money that changed hands or, for futures, what the contracts stood for."""
    if i.asset_class is AssetClass.REPO:
        return f.quantity
    return f.quantity * f.price * i.multiplier


def costs(
    orders: Iterable[Order],
    fills: Iterable[Fill],
    instruments: Mapping[str, Instrument],
    usd_rate: Callable[[str], Decimal],
) -> list[CostGroup]:
    """The total first, then by how each order was sent, then by product."""

    def sent(order: Order) -> str:
        if order.algo_id:
            return BY_ALGORITHM
        return FROM_DEALERS if order.venue == DEALER_VENUE else SENT[order.type]

    found: dict[tuple[str, str], CostGroup] = {("", "Total"): CostGroup("", "Total")}
    for name in (*SENT.values(), BY_ALGORITHM, FROM_DEALERS):
        found["Sent as", name] = CostGroup("Sent as", name)
    for asset in AssetClass:
        found["Product", asset] = CostGroup("Product", asset)

    groups_of = {}
    for order in orders:
        if order.filled_quantity:
            product = instruments[order.symbol].asset_class
            groups_of[order.id] = [
                found["", "Total"], found["Sent as", sent(order)], found["Product", product],
            ]  # fmt: skip
            for group in groups_of[order.id]:
                group.orders += 1
                group.slippage += order.cost_usd
    for fill in fills:
        i = instruments[fill.symbol]
        rate = usd_rate(i.currency)
        for group in groups_of.get(fill.order_id, ()):
            group.traded += _value(fill, i) * rate
            group.fees += fill.commission * rate
    return [g for g in found.values() if g.orders]
