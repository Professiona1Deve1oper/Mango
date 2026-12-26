"""Closed trades: from opening a position in something to being flat again.

Adding to a position or closing part of it belongs to the same trade. Results
include fees and interest, and come from the ledger like positions do.
"""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from decimal import Decimal

from .domain import ZERO, AssetClass, Fill, Instrument, Settlement
from .positions import Position


@dataclass(frozen=True)
class ClosedTrade:
    symbol: str
    quantity: Decimal  # the most held at once, negative if short
    opened_at: datetime
    closed_at: datetime
    pnl: Decimal  # in USD, once it has been through `TradeLog.closed`
    note: str = ""  # those on its orders, joined


@dataclass(frozen=True)
class TradeStats:
    trades: int
    winners: int
    losers: int  # the rest broke even
    average_win: Decimal | None
    average_loss: Decimal | None
    profit_factor: Decimal | None  # money won for each dollar lost
    best: Decimal | None
    worst: Decimal | None
    total: Decimal


@dataclass(frozen=True)
class Group:
    """How closed trades with something in common have done."""

    by: str  # what they have in common
    name: str
    stats: TradeStats


HELD_FOR = (
    (timedelta(hours=1), "Under an hour"),
    (timedelta(days=1), "Under a day"),
    (timedelta(days=7), "Under a week"),
    (timedelta.max, "A week or more"),
)


@dataclass
class _Open:
    since: datetime
    most: Decimal
    # The position's result when this trade began, from earlier trades.
    result_before: Decimal
    order_ids: dict[str, None] = field(default_factory=dict)  # a set that keeps its order


def _result(p: Position) -> Decimal:
    return p.realized + p.interest - p.commission


class TradeLog:
    def __init__(self) -> None:
        self._open: dict[str, _Open] = {}
        # With each trade's currency and orders.
        self._closed: list[tuple[ClosedTrade, str, list[str]]] = []

    def record(self, position: Position, entry: Fill | Settlement, book: Callable) -> None:
        """Apply `entry` to `position` through `book`, noting any trade it ends."""
        symbol, before, result_before = entry.symbol, position.quantity, _result(position)
        book(entry)
        after = position.quantity
        trade = self._open.get(symbol)
        if trade is None and before == 0:
            trade = self._open[symbol] = _Open(entry.ts, ZERO, result_before)
        order_id = getattr(entry, "order_id", "")  # a settlement has no order
        if order_id:
            trade.order_ids[order_id] = None
        if before and (after == 0 or (after > 0) != (before > 0)):
            closed = ClosedTrade(
                symbol, trade.most, trade.since, entry.ts, _result(position) - trade.result_before
            )
            self._closed.append((closed, position.instrument.currency, list(trade.order_ids)))
            trade = self._open[symbol] = _Open(entry.ts, ZERO, _result(position))
            if order_id:  # it may have opened the other way
                trade.order_ids[order_id] = None
        if abs(after) > abs(trade.most):
            trade.most = after
        if after == 0:
            del self._open[symbol]

    def closed(
        self, usd_rate: Callable[[str], Decimal], note: Callable[[str], str] = lambda _: ""
    ) -> list[ClosedTrade]:
        """Oldest first, at today's exchange rates, like every other figure."""
        return [
            replace(
                t,
                pnl=t.pnl * usd_rate(currency),
                note=". ".join(n.rstrip(".") for id in order_ids if (n := note(id))),
            )
            for t, currency, order_ids in self._closed
        ]


def stats(trades: Iterable[ClosedTrade]) -> TradeStats:
    results = [round(t.pnl, 2) for t in trades]
    wins, losses = [r for r in results if r > 0], [r for r in results if r < 0]
    return TradeStats(
        trades=len(results),
        winners=len(wins),
        losers=len(losses),
        average_win=sum(wins) / len(wins) if wins else None,
        average_loss=sum(losses) / len(losses) if losses else None,
        profit_factor=sum(wins) / -sum(losses) if losses else None,
        best=max(results, default=None),
        worst=min(results, default=None),
        total=sum(results, ZERO),
    )


def breakdown(
    trades: list[ClosedTrade], instruments: Mapping[str, Instrument]
) -> list[Group]:
    """Trades grouped by product, direction and how long they were held. Every trade is
    in one group of each kind, and those without trades are left out."""
    kinds: dict[str, tuple[Iterable[str], Callable[[ClosedTrade], str]]] = {
        "Product": (AssetClass, lambda t: instruments[t.symbol].asset_class),
        "Direction": (("Long", "Short"), lambda t: "Long" if t.quantity > 0 else "Short"),
        "Held for": (
            [name for _, name in HELD_FOR],
            lambda t: next(n for most, n in HELD_FOR if t.closed_at - t.opened_at < most),
        ),
    }
    groups = []
    for by, (names, name_of) in kinds.items():
        found: dict[str, list[ClosedTrade]] = {}
        for t in trades:
            found.setdefault(name_of(t), []).append(t)
        groups += [Group(by, str(n), stats(found[n])) for n in names if n in found]
    return groups
