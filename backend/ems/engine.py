"""The order engine: validation, risk, routing, order state and positions.

It is synchronous and single-threaded. Callers on an event loop need no locks,
and tests need no event loop.
"""

import contextlib
import itertools
import logging
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from decimal import Decimal

from . import analytics as an
from . import dates, risk
from .domain import (
    ZERO,
    AssetClass,
    ExecutionReport,
    Fill,
    Instrument,
    Order,
    OrderEvent,
    OrderRequest,
    OrderStatus,
    OrderType,
    Quote,
    ReportKind,
    now,
)
from .positions import Position
from .store import Store
from .venues import Venue

log = logging.getLogger(__name__)

NO_STOPS = (AssetClass.BOND, AssetClass.REPO)


class UnknownOrder(Exception):
    pass


class DuplicateOrder(Exception):
    pass


@dataclass(frozen=True)
class PositionView:
    """A position valued at the current mid, with every amount in USD."""

    symbol: str
    quantity: Decimal
    average_price: Decimal
    mark: Decimal
    unrealized: Decimal
    realized: Decimal
    commission: Decimal
    exposure: Decimal
    dv01: Decimal


@dataclass(frozen=True)
class Account:
    net_pnl: Decimal
    unrealized: Decimal
    realized: Decimal
    commission: Decimal
    gross_exposure: Decimal  # excludes repo
    net_dv01: Decimal
    repo_borrowed: Decimal
    repo_lent: Decimal


class Engine:
    def __init__(
        self,
        instruments: Mapping[str, Instrument],
        venues: Mapping[AssetClass, Venue],
        limits: risk.RiskLimits | None = None,
        store: Store | None = None,
    ):
        self.store = store or Store()
        # Today's catalogue, plus anything ever traded.
        self.instruments = dict(instruments)
        for instrument in self.store.instruments():
            self.instruments.setdefault(instrument.symbol, instrument)
        self.limits = limits or risk.RiskLimits()
        self.quotes: dict[str, Quote] = {}
        self.analytics: dict[str, an.Analytics] = {}
        self.opening_mids: dict[str, Decimal] = {}
        self.orders: dict[str, Order] = {}
        self.fills: list[Fill] = []
        self.positions: dict[str, Position] = {}
        self.kill_switch = self.store.get("kill_switch") == "on"
        self._venues = venues
        self._requests: dict[str, tuple[OrderRequest, Order]] = {}
        self._executions: set[tuple[str, str]] = set()
        self._changed_orders: dict[str, Order] = {}
        self._new_entries: list[Fill] = []
        self._save_depth = 0
        for order, request in self.store.orders():
            self.orders[order.id] = order
            self._requests[order.client_order_id] = (request, order)
        for entry in self.store.ledger():
            self._book(entry)
        self._ids = itertools.count(len(self.orders) + 1)
        for venue in venues.values():
            venue.connect(self.on_report)

    def resume(self) -> None:
        """Hand orders left open by the last run back to their venues."""
        for order in self.open_orders():
            self._venue_for(order).restore(order)

    def held(self) -> set[str]:
        """Symbols that need prices whether or not they are still listed."""
        return {s for s, p in self.positions.items() if p.quantity} | {
            o.symbol for o in self.open_orders()
        }

    # --- Saving ---

    @contextlib.contextmanager
    def _saving(self) -> Iterator[None]:
        """Save what changed inside the block, in one transaction, when it ends.

        Blocks nest, because a venue may report a fill while it is being sent
        the order. Changes are saved even after an error: they did happen.
        """
        self._save_depth += 1
        try:
            yield
        finally:
            self._save_depth -= 1
            if self._save_depth == 0:
                self._save()

    def _save(self) -> None:
        orders, entries = self._changed_orders, self._new_entries
        self._changed_orders, self._new_entries = {}, []
        if orders or entries:
            self.store.write(
                orders=[(o, self._requests[o.client_order_id][0]) for o in orders.values()],
                ledger=entries,
                instruments=[
                    i for o in orders.values() if (i := self.instruments.get(o.symbol))
                ],
            )

    def _book(self, entry: Fill) -> None:
        self.fills.append(entry)
        self._executions.add((entry.venue, entry.execution_id))
        instrument = self.instruments[entry.symbol]
        self.positions.setdefault(entry.symbol, Position(instrument)).apply(entry)

    def _venue_for(self, order: Order) -> Venue:
        return self._venues[self.instruments[order.symbol].asset_class]

    # --- Market data ---

    def on_quotes(self, quotes: Iterable[Quote]) -> None:
        updated = list(quotes)
        for quote in updated:
            self.quotes[quote.symbol] = quote
            self.opening_mids.setdefault(quote.symbol, quote.mid)
        # Second pass: an option needs its underlying's new quote as well.
        for quote in updated:
            values = an.analyse(self.instruments[quote.symbol], self.quotes)
            if values is not None:
                self.analytics[quote.symbol] = values

    # --- Orders ---

    def submit(self, request: OrderRequest) -> Order:
        """Enter an order. A failed check returns a REJECTED order, on the record.

        Resending the same request with the same client_order_id returns the
        original order, so a retry after a lost response cannot trade twice.
        """
        if known := self._requests.get(request.client_order_id):
            original, order = known
            if original != request:
                raise DuplicateOrder(request.client_order_id)
            return order

        instrument = self.instruments.get(request.symbol)
        venue = self._venues.get(instrument.asset_class) if instrument else None
        order = Order(
            id=f"O{next(self._ids):06d}",
            client_order_id=request.client_order_id,
            symbol=request.symbol,
            side=request.side,
            type=request.type,
            quantity=request.quantity,
            limit_price=request.limit_price,
            limit_yield=request.limit_yield,
            stop_price=request.stop_price,
            time_in_force=request.time_in_force,
            venue=venue.name if venue else "",
        )
        before = self._worst_case_positions()
        self._requests[request.client_order_id] = (request, order)
        self.orders[order.id] = order
        self._record(order, OrderStatus.PENDING_NEW, "Received")

        reason = self._validate(order, instrument, venue) or risk.check(
            order, instrument, self.limits, self.quotes, self.analytics, self.instruments,
            before, self._worst_case_positions(),
        )  # fmt: skip
        if reason:
            with self._saving():
                self._reject(order, reason)
            return order

        with self._saving():
            # On record before it leaves, so a crash cannot leave a live order
            # that we know nothing about.
            self._save()
            try:
                venue.submit(order)
            except Exception:
                log.exception("Could not route %s to %s", order.id, venue.name)
                self._reject(order, f"Could not send to {venue.name}")
        return order

    def cancel(self, order_id: str) -> Order:
        order = self.orders.get(order_id)
        if order is None:
            raise UnknownOrder(order_id)
        if order.status.is_open and order.status is not OrderStatus.PENDING_CANCEL:
            previous = order.status
            with self._saving():
                self._record(order, OrderStatus.PENDING_CANCEL, "Cancel requested")
                try:
                    self._venue_for(order).cancel(order)
                except Exception:
                    log.exception("Could not send cancel for %s", order.id)
                    self._record(order, previous, "Cancel could not be sent")
        return order

    def cancel_all(self) -> None:
        for order in self.open_orders():
            self.cancel(order.id)

    def set_kill_switch(self, engaged: bool) -> None:
        """Engaging blocks new orders first, then cancels everything open."""
        self.kill_switch = engaged
        self.store.put("kill_switch", "on" if engaged else "off")
        if engaged:
            self.cancel_all()

    def open_orders(self) -> list[Order]:
        return [o for o in self.orders.values() if o.status.is_open]

    def _validate(
        self, order: Order, instrument: Instrument | None, venue: Venue | None
    ) -> str | None:
        """Fill in a limit price given as a yield, and check the order's terms."""
        if self.kill_switch:
            return "Kill switch is on"
        if instrument is None:
            return "Unknown symbol"
        if venue is None:
            return f"No venue for {instrument.asset_class}"
        today = dates.trade_date()
        last_day = instrument.expiry or instrument.maturity
        if last_day and last_day < today:
            return "Instrument has expired"
        if instrument.start_date and instrument.start_date != dates.next_settlement_day(today):
            return "Repo dates are out of date; restart the server to roll them"
        if order.type is OrderType.STOP and instrument.asset_class in NO_STOPS:
            return f"Stop orders are not supported for {instrument.asset_class.lower()}s"
        if order.quantity % instrument.lot:
            return f"Quantity must be a multiple of {instrument.lot:f}"
        if order.limit_yield is not None:
            if instrument.asset_class is not AssetClass.BOND:
                return "Only bonds can be ordered by yield"
            order.limit_price = an.price_at_yield(instrument, order.limit_yield, order.side)
        for price in (order.limit_price, order.stop_price):
            if price is not None and price % instrument.tick:
                return f"Price must be a multiple of {instrument.tick:f}"
        return None

    def _worst_case_positions(self) -> dict[str, Decimal]:
        """The larger of each instrument's long and short, if open orders filled."""
        longs = {s: p.quantity for s, p in self.positions.items()}
        shorts = {s: -p.quantity for s, p in self.positions.items()}
        for order in self.open_orders():
            side = longs if order.side.sign > 0 else shorts
            side[order.symbol] = side.get(order.symbol, ZERO) + order.remaining
        worst = {
            s: max(longs.get(s, ZERO), shorts.get(s, ZERO)) for s in longs.keys() | shorts.keys()
        }
        return {s: quantity for s, quantity in worst.items() if quantity}

    # --- Venue reports ---

    def on_report(self, report: ExecutionReport) -> None:
        with self._saving():
            self._on_report(report)

    def _on_report(self, report: ExecutionReport) -> None:
        order = self.orders.get(report.order_id)
        if order is None:
            log.error("Report for unknown order: %s", report)
            return
        if report.kind is ReportKind.FILL:
            self._on_fill(order, report)
            return
        if not order.status.is_open:
            log.warning("%s is %s; ignored %s", order.id, order.status, report.kind)
            return
        cancelling = order.status is OrderStatus.PENDING_CANCEL
        match report.kind:
            case ReportKind.ACCEPTED:
                status = order.status if cancelling else OrderStatus.WORKING
                self._record(order, status, f"Accepted by {order.venue}")
            case ReportKind.TRIGGERED:
                order.triggered = True
                self._record(order, order.status, "Stop triggered")
            case ReportKind.CANCELED:
                order.reason = report.reason
                self._record(order, OrderStatus.CANCELED, report.reason)
            case ReportKind.CANCEL_REJECTED:
                status = (
                    OrderStatus.PARTIALLY_FILLED if order.filled_quantity else OrderStatus.WORKING
                )
                self._record(order, status, f"Cancel rejected: {report.reason}")
            case ReportKind.REJECTED:
                self._reject(order, report.reason)

    def _on_fill(self, order: Order, report: ExecutionReport) -> None:
        if (order.venue, report.execution_id) in self._executions:
            log.warning("Ignored duplicate execution %s", report.execution_id)
            return
        fill = self._make_fill(order, report)
        self._book(fill)
        self._new_entries.append(fill)

        already = order.average_price or ZERO
        total = order.filled_quantity + fill.quantity
        order.average_price = (
            already * order.filled_quantity + fill.price * fill.quantity
        ) / total
        order.filled_quantity = total

        # A fill is real even if it crossed with a cancel, so it always counts
        # towards the position. It never reopens an order that has closed.
        if order.status.is_open and total >= order.quantity:
            status = OrderStatus.FILLED
        elif order.status in (OrderStatus.PENDING_NEW, OrderStatus.WORKING):
            status = OrderStatus.PARTIALLY_FILLED
        else:
            status = order.status
        if total > order.quantity:
            log.error("%s is overfilled: %s of %s", order.id, total, order.quantity)
        self._record(order, status, f"Filled {fill.quantity:f} at {fill.price:f}")

    def _make_fill(self, order: Order, report: ExecutionReport) -> Fill:
        i = self.instruments[order.symbol]
        settle = an.settle_date(i)
        extra = {}
        if i.asset_class is AssetClass.BOND:
            per_100 = an.pricing.accrued_interest(float(i.coupon), i.maturity, settle)
            extra["yield_pct"] = round(Decimal(an.yield_at(i, report.price)), 4)
            extra["accrued_interest"] = round(Decimal(per_100) * report.quantity / 100, 2)
        elif i.asset_class is AssetClass.REPO:
            extra["repo_interest"] = round(report.price * report.quantity * i.multiplier, 2)
            extra["end_date"] = i.end_date
        return Fill(
            execution_id=report.execution_id,
            order_id=order.id,
            symbol=order.symbol,
            side=order.side,
            quantity=report.quantity,
            price=report.price,
            commission=report.commission,
            venue=order.venue,
            settle_date=settle,
            **extra,
        )

    def _reject(self, order: Order, reason: str) -> None:
        order.reason = reason
        self._record(order, OrderStatus.REJECTED, reason)

    def _record(self, order: Order, status: OrderStatus, text: str) -> None:
        order.status = status
        order.events.append(OrderEvent(now(), status, text))
        self._changed_orders[order.id] = order

    # --- Valuation ---

    def position_views(self) -> list[PositionView]:
        views = []
        for symbol, p in self.positions.items():
            fx = an.usd_rate(p.instrument.currency, self.quotes)
            mark = self.quotes[symbol].mid
            values = self.analytics[symbol]
            views.append(
                PositionView(
                    symbol=symbol,
                    quantity=p.quantity,
                    average_price=p.average_price,
                    mark=mark,
                    unrealized=p.unrealized(mark) * fx,
                    realized=p.realized * fx,
                    commission=p.commission * fx,
                    exposure=p.quantity * values.exposure,
                    dv01=p.quantity * values.dv01,
                )
            )
        return views

    def account(self, views: list[PositionView]) -> Account:
        def total(values: Iterable[Decimal]) -> Decimal:
            return sum(values, ZERO)

        def is_repo(v: PositionView) -> bool:
            return self.instruments[v.symbol].asset_class is AssetClass.REPO

        unrealized = total(v.unrealized for v in views)
        realized = total(v.realized for v in views)
        commission = total(v.commission for v in views)
        repo = [v.exposure for v in views if is_repo(v)]
        return Account(
            net_pnl=unrealized + realized - commission,
            unrealized=unrealized,
            realized=realized,
            commission=commission,
            gross_exposure=total(abs(v.exposure) for v in views if not is_repo(v)),
            net_dv01=total(v.dv01 for v in views),
            repo_borrowed=total(e for e in repo if e > 0),
            repo_lent=-total(e for e in repo if e < 0),
        )
