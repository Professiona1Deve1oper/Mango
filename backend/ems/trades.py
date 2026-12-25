"""Closed trades: from opening a position in something to being flat again.

Adding to a position or closing part of it belongs to the same trade. Results
include fees and interest, and come from the ledger like positions do.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal

from .domain import ZERO, Fill, Settlement
from .positions import Position


@dataclass(frozen=True)
class ClosedTrade:
    symbol: str
    quantity: Decimal  # the most held at once, negative if short
    opened_at: datetime
    closed_at: datetime
    pnl: Decimal  # in USD, once it has been through `TradeLog.closed`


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


@dataclass
class _Open:
    since: datetime
    most: Decimal
    # The position's result when this trade began, from earlier trades.
    result_before: Decimal


def _result(p: Position) -> Decimal:
    return p.realized + p.interest - p.commission


class TradeLog:
    def __init__(self) -> None:
        self._open: dict[str, _Open] = {}
        self._closed: list[tuple[ClosedTrade, str]] = []

    def record(self, position: Position, entry: Fill | Settlement, book: Callable) -> None:
        """Apply `entry` to `position` through `book`, noting any trade it ends."""
        symbol, before, result_before = entry.symbol, position.quantity, _result(position)
        book(entry)
        after = position.quantity
        trade = self._open.get(symbol)
        if trade is None and before == 0:
            trade = self._open[symbol] = _Open(entry.ts, ZERO, result_before)
        if before and (after == 0 or (after > 0) != (before > 0)):
            closed = ClosedTrade(
                symbol, trade.most, trade.since, entry.ts, _result(position) - trade.result_before
            )
            self._closed.append((closed, position.instrument.currency))
            trade = self._open[symbol] = _Open(entry.ts, ZERO, _result(position))
        if abs(after) > abs(trade.most):
            trade.most = after
        if after == 0:
            del self._open[symbol]

    def closed(self, usd_rate: Callable[[str], Decimal]) -> list[ClosedTrade]:
        """Oldest first, at today's exchange rates, like every other figure."""
        return [replace(t, pnl=t.pnl * usd_rate(currency)) for t, currency in self._closed]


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
    )
