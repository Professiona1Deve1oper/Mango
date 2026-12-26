"""A simulated venue that matches orders against the simulated quotes.

Orders trade at the opposing best price and only up to the size shown there, so
large orders fill in pieces as new quotes arrive. Orders on the same symbol
share that size, first come first served.
"""

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from uuid import uuid4

from ..domain import (
    ExecutionReport,
    Order,
    OrderStatus,
    Quote,
    ReportKind,
    Side,
    TimeInForce,
)
from . import ReportHandler

CENT = Decimal("0.01")


@dataclass
class _Resting:
    order_id: str
    symbol: str
    side: Side
    remaining: Decimal
    limit: Decimal | None
    stop: Decimal | None


class SimulatedVenue:
    ends_day_orders = False
    fills_at_once = True

    def __init__(self, name: str, commission: Callable[[Decimal], Decimal]):
        """`commission` maps a filled quantity to a fee."""
        self.name = name
        self._commission = commission
        self._report: ReportHandler = lambda report: None
        self._quotes: dict[str, Quote] = {}
        self._available: dict[tuple[str, Side], Decimal] = {}
        self._resting: dict[str, _Resting] = {}

    def connect(self, on_report: ReportHandler) -> None:
        self._report = on_report

    def submit(self, order: Order) -> None:
        quote = self._quotes.get(order.symbol)
        if quote is None:
            self._send(ReportKind.REJECTED, order.id, reason="Unknown symbol at venue")
            return
        resting = _Resting(
            order.id, order.symbol, order.side, order.quantity, order.limit_price, order.stop_price
        )
        self._resting[order.id] = resting
        self._send(ReportKind.ACCEPTED, order.id)

        if order.time_in_force is TimeInForce.FOK and self._fillable(resting) < order.quantity:
            self._drop(resting, "Could not fill in full")
            return
        self._match(resting)
        if order.time_in_force is TimeInForce.IOC and order.id in self._resting:
            self._drop(resting, "Unfilled remainder of IOC order")

    def fillable(self, order: Order) -> Decimal:
        """How much of a market order would fill if it were sent now."""
        return self._available.get((order.symbol, order.side), Decimal(0))

    def cancel(self, order: Order) -> None:
        if resting := self._resting.get(order.id):
            self._drop(resting, "Cancelled by user")
        else:
            self._send(ReportKind.CANCEL_REJECTED, order.id, reason="Order is not working")

    def amend(self, order: Order) -> None:
        resting, terms = self._resting.get(order.id), order.amendment
        if resting is None or terms.quantity <= order.filled_quantity:
            self._send(ReportKind.AMEND_REJECTED, order.id, reason="Too late to amend")
            return
        resting.remaining = terms.quantity - order.filled_quantity
        resting.limit = terms.limit_price
        if resting.stop is not None:
            resting.stop = terms.stop_price
        self._send(ReportKind.AMENDED, order.id)
        self._match(resting)

    def restore(self, order: Order) -> None:
        # Nothing traded while the server was down, as this venue was down too.
        resting = _Resting(
            order.id, order.symbol, order.side, order.remaining, order.limit_price,
            None if order.triggered else order.stop_price,
        )  # fmt: skip
        self._resting[order.id] = resting
        if order.status is OrderStatus.PENDING_CANCEL:
            self._drop(resting, "Cancelled by user")
        elif order.status is OrderStatus.PENDING_NEW:
            self._send(ReportKind.ACCEPTED, order.id)
        if order.amendment and order.id in self._resting:
            self.amend(order)

    def on_quote(self, quote: Quote) -> None:
        self._quotes[quote.symbol] = quote
        self._available[quote.symbol, Side.BUY] = quote.ask_size
        self._available[quote.symbol, Side.SELL] = quote.bid_size
        for resting in [r for r in self._resting.values() if r.symbol == quote.symbol]:
            self._match(resting)

    def _touch(self, r: _Resting) -> Decimal:
        quote = self._quotes[r.symbol]
        return quote.ask if r.side is Side.BUY else quote.bid

    def _fillable(self, r: _Resting) -> Decimal:
        if r.limit is not None and (self._touch(r) - r.limit) * r.side.sign > 0:
            return Decimal(0)
        return min(r.remaining, self._available[r.symbol, r.side])

    def _match(self, r: _Resting) -> None:
        if r.stop is not None:
            if (self._touch(r) - r.stop) * r.side.sign < 0:
                return
            r.stop = None
            self._send(ReportKind.TRIGGERED, r.order_id)
        quantity = self._fillable(r)
        if quantity <= 0:
            return
        self._available[r.symbol, r.side] -= quantity
        r.remaining -= quantity
        if r.remaining == 0:
            del self._resting[r.order_id]
        self._send(
            ReportKind.FILL,
            r.order_id,
            execution_id=uuid4().hex,
            quantity=quantity,
            price=self._touch(r),
            commission=self._commission(quantity).quantize(CENT),
        )

    def _drop(self, r: _Resting, reason: str) -> None:
        del self._resting[r.order_id]
        self._send(ReportKind.CANCELED, r.order_id, reason=reason)

    def _send(self, kind: ReportKind, order_id: str, **details) -> None:
        self._report(ExecutionReport(kind, order_id, **details))
