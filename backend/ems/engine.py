"""The order engine: validation, risk, routing, order state and positions.

It is synchronous and single-threaded. Callers on an event loop need no locks,
and tests need no event loop.
"""

import contextlib
import dataclasses
import itertools
import logging
from collections.abc import Iterable, Iterator, Mapping, Set
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from . import analytics as an
from . import dates, interest, margin, risk, stress, value_at_risk
from .costs import CostGroup, costs
from .domain import (
    ZERO,
    AmendRequest,
    AssetClass,
    CashInterest,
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
    Settlement,
    SettlementKind,
    Side,
    Terms,
    TimeInForce,
    Transfer,
    now,
)
from .positions import Position, cash_moved
from .store import Entry, Store
from .trades import ClosedTrade, TradeLog
from .venues import Venue
from .what_if import WhatIf, what_if

log = logging.getLogger(__name__)

NO_STOPS = (AssetClass.BOND, AssetClass.REPO)
STARTING_CASH = Decimal(10_000_000)
LOSS_REASON = "Today's loss reached its limit"


class UnknownOrder(Exception):
    pass


class SpreadRefused(Exception):
    """Nothing was sent."""


class DuplicateOrder(Exception):
    pass


class TransferRefused(Exception):
    pass


class AmendRefused(Exception):
    """The order carries on unchanged. The message says why."""


@dataclass(frozen=True)
class PositionView:
    """A position valued at the current mid, with every amount in USD."""

    symbol: str
    quantity: Decimal
    average_price: Decimal
    mark: Decimal | None  # None once the instrument has expired
    unrealized: Decimal
    realized: Decimal
    carry: Decimal
    commission: Decimal
    exposure: Decimal
    stock_delta: Decimal  # how a move in stocks reaches it, as USD of stock held
    dv01: Decimal


@dataclass(frozen=True)
class Account:
    net_pnl: Decimal
    unrealized: Decimal
    realized: Decimal
    carry: Decimal
    commission: Decimal
    gross_exposure: Decimal  # excludes repo
    net_dv01: Decimal
    stock_delta: Decimal
    repo_borrowed: Decimal
    repo_lent: Decimal


@dataclass(frozen=True)
class Upcoming:
    """Something that will happen to a position by itself."""

    symbol: str
    quantity: Decimal
    date: date
    kind: SettlementKind
    text: str
    cash: Decimal | None = None  # in USD, negative if paid out, where it is known


class Engine:
    def __init__(
        self,
        instruments: Mapping[str, Instrument],
        venues: Mapping[AssetClass, Venue],
        limits: risk.RiskLimits | None = None,
        store: Store | None = None,
    ):
        self.store = store or Store()
        saved_limits = self.store.get("risk_limits")
        self.limits = limits or (
            risk.limits_json.validate_json(saved_limits) if saved_limits else risk.RiskLimits()
        )
        # Today's catalogue, plus anything ever traded.
        self.instruments = dict(instruments)
        for instrument in self.store.instruments():
            self.instruments.setdefault(instrument.symbol, instrument)
        self.quotes: dict[str, Quote] = {}
        self.analytics: dict[str, an.Analytics] = {}
        self.opening_mids: dict[str, Decimal] = {}
        self.orders: dict[str, Order] = {}
        self._open: dict[str, Order] = {}  # those still working, for speed
        self.fills: list[Fill] = []
        self.settlements: list[Settlement] = []
        self.transfers: list[Transfer] = []
        self.cash_interest: list[CashInterest] = []
        self.positions: dict[str, Position] = {}
        self._trades = TradeLog()
        saved_date = self.store.get("trade_date")
        # The day positions were last rolled to.
        self.date = date.fromisoformat(saved_date) if saved_date else dates.trade_date()
        self.kill_switch = self.store.get("kill_switch") == "on"
        # Whether today's loss has reached its limit.
        self.loss_stopped = self.store.get("loss_stopped") == self.date.isoformat()
        self._venues = venues
        self._requests: dict[str, tuple[OrderRequest, Order]] = {}
        self._executions: set[tuple[str, str]] = set()
        self._changed_orders: dict[str, Order] = {}
        self._new_entries: list[Entry] = []
        self._new_settings: dict[str, str] = {}
        self._save_depth = 0
        # Why Mango itself cancelled an order, to show instead of the venue's reason.
        self._cancel_reasons: dict[str, str] = {}
        for order, request in self.store.orders():
            self.orders[order.id] = order
            if order.status.is_open:
                self._open[order.id] = order
            self._requests[order.client_order_id] = (request, order)
        for entry in self.store.ledger():
            self._book(entry)
        self._ids = itertools.count(len(self.orders) + 1)
        if not self.transfers:  # new, or saved before cash was tracked
            # Dated from the last day on record, so that day's cash is not in debt.
            self._pay(STARTING_CASH, self.date)
        self._venues_by_name: dict[str, Venue] = {}
        for venue in venues.values():
            self.add_venue(venue)

    def add_venue(self, venue: Venue) -> None:
        """Connect a venue that orders are sent to by name."""
        self._venues_by_name[venue.name] = venue
        venue.connect(self.on_report)

    def resume(self) -> None:
        """Hand orders left open by the last run back to their venues."""
        for order in self.open_orders():
            self._venue_for(order).restore(order)

    def needs_quotes(self, listed: Set[str]) -> set[str]:
        """What is listed, what is still held, and the stocks behind any options."""
        symbols = set(listed)
        symbols |= {s for s, p in self.positions.items() if p.quantity}
        symbols |= {o.symbol for o in self.open_orders()}
        return symbols | {u for s in symbols if (u := self.instruments[s].underlying)}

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
        orders, entries, settings = self._changed_orders, self._new_entries, self._new_settings
        self._changed_orders, self._new_entries, self._new_settings = {}, [], {}
        if orders or entries or settings:
            self.store.write(
                orders=[(o, self._requests[o.client_order_id][0]) for o in orders.values()],
                ledger=entries,
                instruments=[
                    i for x in (*orders.values(), *entries)
                    if not isinstance(x, (Transfer, CashInterest))
                    and (i := self.instruments.get(x.symbol))
                ],
                settings=settings,
            )

    def _book(self, entry: Entry) -> None:
        """Apply a ledger entry. Also replays the ledger at startup."""
        if isinstance(entry, Transfer):
            self.transfers.append(entry)
            return
        if isinstance(entry, CashInterest):
            self.cash_interest.append(entry)
            return
        position = self.positions.setdefault(
            entry.symbol, Position(self.instruments[entry.symbol])
        )
        if isinstance(entry, Fill):
            self.fills.append(entry)
            self._executions.add((entry.venue, entry.execution_id))
            self._trades.record(position, entry, position.apply)
        else:
            self.settlements.append(entry)
            self._trades.record(position, entry, position.settle)

    def _post(self, entry: Entry) -> None:
        self._book(entry)
        self._new_entries.append(entry)

    def _venue_for(self, order: Order) -> Venue:
        return self._venues_by_name[order.venue]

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

    def relist(self, listed: Mapping[str, Instrument]) -> None:
        """Change what is on offer. Anything still held or working stays."""
        self.instruments.update(listed)
        quoted = self.needs_quotes(listed.keys())
        self.quotes = {s: q for s, q in self.quotes.items() if s in quoted}
        self.analytics = {s: a for s, a in self.analytics.items() if s in quoted}

    # --- Orders ---

    def submit(
        self, request: OrderRequest, algo_id: str | None = None, venue: str | None = None
    ) -> Order:
        """Enter an order. A failed check returns a REJECTED order, on the record.

        Resending the same request with the same client_order_id returns the
        original order, so a retry after a lost response cannot trade twice.
        Orders go to the usual venue for the product unless one is named.
        """
        if known := self._requests.get(request.client_order_id):
            original, order = known
            if original != request:
                raise DuplicateOrder(request.client_order_id)
            return order

        before = self._reach()
        order = self._enter(request, algo_id, venue)
        if reason := self._check(order, before, self._reach()):
            with self._saving():
                self._reject(order, reason)
            return order

        with self._saving():
            # On record before it leaves, so a crash cannot leave a live order
            # that we know nothing about.
            self._save()
            return self._route(order)

    def _enter(
        self, request: OrderRequest, algo_id: str | None, venue: str | None = None
    ) -> Order:
        """Put a new order on record."""
        order = self._make_order(request, f"O{next(self._ids):06d}", algo_id)
        order.venue = venue or order.venue
        self._requests[request.client_order_id] = (request, order)
        self.orders[order.id] = order
        if quote := self.quotes.get(order.symbol):
            order.arrival_price = quote.mid
        self._record(order, OrderStatus.PENDING_NEW, "Received")
        return order

    def _route(self, order: Order) -> Order:
        destination = self._venue_for(order)
        with self._saving():
            try:
                destination.submit(order)
            except Exception:
                log.exception("Could not route %s to %s", order.id, destination.name)
                self._reject(order, f"Could not send to {destination.name}")
        return order

    def submit_together(self, requests: list[OrderRequest]) -> list[Order]:
        """Fill market orders in different instruments all at once, or send none of them.

        They are checked as one trade, so what is bought covers what is sold. Where a
        venue cannot do that, they are sent one by one if each would be accepted.
        """
        known = [r.client_order_id in self._requests for r in requests]
        if all(known):  # sent again after a lost answer
            return [self.submit(r) for r in requests]
        if any(known):
            raise DuplicateOrder(requests[known.index(True)].client_order_id)
        if len({r.symbol for r in requests}) < len(requests):
            raise SpreadRefused("Each side has to be a different instrument")
        if any(r.type is not OrderType.MARKET for r in requests):
            raise SpreadRefused("Only market orders can fill together")

        requests = sorted(requests, key=lambda r: r.side is Side.SELL)
        orders = [self._make_order(r, "", None) for r in requests]
        if reason := next(filter(None, map(self._validate, orders)), None):
            raise SpreadRefused(reason)
        venues = [self._venue_for(o) for o in orders]
        if not all(v.fills_at_once for v in venues):
            if reason := next(filter(None, self.why_not_each(requests)), None):
                raise SpreadRefused(reason)
            return [self.submit(r) for r in requests]

        if reason := self._why_not_together(orders):
            raise SpreadRefused(reason)
        most = min(v.fillable(o) / o.quantity for v, o in zip(venues, orders, strict=True))
        if most < 1:
            share = int(most * min(o.quantity for o in orders))
            raise SpreadRefused(
                f"Only {share} can fill together right now. Send fewer, or try again"
            )
        with self._saving():  # so that a crash cannot keep one side without the other
            return [self._route(self._enter(r, None)) for r in requests]

    def _why_not_together(self, orders: list[Order]) -> str | None:
        for order in orders:
            if order.symbol not in self.analytics:
                return f"There is no price for {order.symbol}"
        before = self._reach()
        after = self._reach_after(before, [(o.symbol, o.quantity * o.side.sign) for o in orders])
        for order in orders:
            if reason := self._check_limits(order, before, after):
                return reason
        return self._check_equity(before, after)

    def is_known(self, client_order_id: str) -> bool:
        return client_order_id in self._requests

    def request_for(self, order: Order) -> OrderRequest:
        return self._requests[order.client_order_id][0]

    def why_not(self, request: OrderRequest) -> str | None:
        """Why an order would be rejected right now, without sending it."""
        return self.why_not_each([request])[0]

    def why_not_each(self, requests: Iterable[OrderRequest]) -> list[str | None]:
        """The same for several orders sent in turn, each on top of those before it."""
        reasons = []
        passed: list[Order] = []
        for request in requests:
            order = self._make_order(request, "", None)
            reason = self._check(order, self._reach(passed), self._reach([*passed, order]))
            reasons.append(reason)
            if reason is None:
                passed.append(order)
        return reasons

    def _make_order(self, request: OrderRequest, id: str, algo_id: str | None) -> Order:
        instrument = self.instruments.get(request.symbol)
        venue = self._venues.get(instrument.asset_class) if instrument else None
        return Order(
            id=id,
            algo_id=algo_id,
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

    def cancel(self, order_id: str, reason: str | None = None) -> Order:
        """Ask the venue to cancel. Give a reason if it was not the user's choice."""
        order = self.orders.get(order_id)
        if order is None:
            raise UnknownOrder(order_id)
        if order.status.is_open and order.status is not OrderStatus.PENDING_CANCEL:
            previous = order.status
            if reason:
                self._cancel_reasons[order_id] = reason
            with self._saving():
                self._record(
                    order, OrderStatus.PENDING_CANCEL,
                    f"Cancel requested: {reason}" if reason else "Cancel requested",
                )  # fmt: skip
                try:
                    self._venue_for(order).cancel(order)
                except Exception:
                    log.exception("Could not send cancel for %s", order.id)
                    self._record(order, previous, "Cancel could not be sent")
        return order

    def amend(self, order_id: str, request: AmendRequest) -> Order:
        order = self.orders.get(order_id)
        if order is None:
            raise UnknownOrder(order_id)
        with self._saving():
            before = self._reach()
            reason = self._prepare_amendment(order, request, before)
            if reason:
                if order.status.is_open:
                    self._record(order, order.status, f"Amendment refused: {reason}")
                raise AmendRefused(reason)
            self._record(order, order.status, "Amendment sent")
            self._save()
            try:
                self._venue_for(order).amend(order)
            except Exception:
                log.exception("Could not send amendment for %s", order.id)
                order.amendment = None
                self._record(order, order.status, "Amendment could not be sent")
                raise AmendRefused("The amendment could not be sent") from None
        return order

    def _prepare_amendment(
        self, order: Order, request: AmendRequest, before: Mapping[str, risk.Reach]
    ) -> str | None:
        """Set `order.amendment`, or say why it is not allowed."""
        if not order.status.is_open:
            return "The order is no longer working"
        if order.algo_id:
            return f"{order.algo_id} controls this order"
        if order.status is OrderStatus.PENDING_CANCEL or order.amendment:
            return "The order is already being changed"
        by_price = request.limit_price is not None
        by_yield = request.limit_yield is not None
        if (by_price or by_yield) and order.type is not OrderType.LIMIT:
            return "Only limit orders have a limit"
        if request.stop_price is not None and (
            order.type is not OrderType.STOP or order.triggered
        ):
            return "Only stop orders that have not triggered have a stop price"

        proposed = dataclasses.replace(
            order,
            quantity=request.quantity or order.quantity,
            limit_price=request.limit_price or order.limit_price,
            limit_yield=request.limit_yield if by_price or by_yield else order.limit_yield,
            stop_price=request.stop_price or order.stop_price,
        )
        if reason := self._validate(proposed):
            return reason
        if proposed.quantity <= order.filled_quantity:
            return f"{order.filled_quantity:f} has already filled; cancel the order instead"
        terms = Terms(
            proposed.quantity, proposed.limit_price, proposed.limit_yield, proposed.stop_price
        )
        if terms == Terms(
            order.quantity, order.limit_price, order.limit_yield, order.stop_price
        ):
            return "Nothing would change"

        order.amendment = terms
        # Only making the order smaller can always go through.
        if proposed.quantity > order.quantity or proposed.limit_price != order.limit_price:
            if reason := self._check_risk(proposed, before, self._reach()):
                order.amendment = None
                return reason
        return None

    def set_note(self, order_id: str, note: str) -> Order:
        """Keep the user's own words with an order, whatever became of it."""
        order = self.orders.get(order_id)
        if order is None:
            raise UnknownOrder(order_id)
        with self._saving():
            order.note = note
            self._changed_orders[order.id] = order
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

    def set_limits(self, limits: risk.RiskLimits) -> None:
        """Applies to new orders. Orders already working are left alone."""
        if limits.max_daily_loss_usd != self.limits.max_daily_loss_usd:
            self._set_loss_stopped(False)  # until the loss is next compared with it
        self.store.put("risk_limits", risk.limits_json.dump_json(limits).decode())
        self.limits = limits

    def stop_for_loss(self) -> None:
        """Allow only orders that close positions for the rest of the day."""
        self._set_loss_stopped(True)
        for order in self.open_orders():
            left = order.quantity - order.filled_quantity
            if not order.algo_id and self.is_opening(order.symbol, order.side, left):
                self.cancel(order.id, LOSS_REASON)

    def _set_loss_stopped(self, stopped: bool) -> None:
        self.loss_stopped = stopped
        self.store.put("loss_stopped", self.date.isoformat() if stopped else "")

    def is_opening(self, symbol: str, side: Side, quantity: Decimal) -> bool:
        """Whether trading this much would do more than close what is held now."""
        position = self.positions.get(symbol)
        return not position or quantity > -position.quantity * side.sign

    def risk_usage(self) -> risk.Usage:
        return risk.usage(risk.largest(self._reach()), self.analytics, self.instruments)

    def max_order_quantity(self, symbol: str) -> Decimal:
        """The most one order may be for under the order value limit, at least one lot."""
        i = self.instruments[symbol]
        if symbol not in self.analytics:
            return i.lot
        limit = self.limits.by_asset[i.asset_class].max_order_usd
        # A little under, as the price moves between working this out and sending.
        lots = limit * Decimal("0.99") / self.analytics[symbol].exposure // i.lot
        return max(lots, Decimal(1)) * i.lot

    def what_if(self, stock: str, on: date, volatility_points: float) -> WhatIf | None:
        return what_if(
            stock, self.positions.values(), self.quotes, self.analytics, on, volatility_points
        )

    def stress(self, name: str, shock: stress.Shock) -> stress.StressResult:
        return stress.run(name, shock, self.positions.values(), self.quotes, self.analytics)

    def value_at_risk(self) -> value_at_risk.ValueAtRisk:
        return value_at_risk.run(self.positions.values(), self.quotes, self.analytics)

    def open_orders(self) -> list[Order]:
        return list(self._open.values())

    def _check(
        self, order: Order, before: Mapping[str, risk.Reach], after: Mapping[str, risk.Reach]
    ) -> str | None:
        return self._validate(order) or self._check_risk(order, before, after)

    def _check_risk(
        self, order: Order, before: Mapping[str, risk.Reach], after: Mapping[str, risk.Reach]
    ) -> str | None:
        return self._check_limits(order, before, after) or self._check_margin(
            order, before, after
        )

    def _check_limits(
        self, order: Order, before: Mapping[str, risk.Reach], after: Mapping[str, risk.Reach]
    ) -> str | None:
        nothing = risk.Reach(ZERO, ZERO)
        if self.loss_stopped and risk.opens(
            order.side, before.get(order.symbol, nothing), after[order.symbol]
        ):
            return f"{LOSS_REASON}. Only orders that close positions go through"
        return risk.check(
            order, self.instruments[order.symbol], self.limits, self.quotes, self.analytics,
            self.instruments, risk.largest(before), risk.largest(after),
        )  # fmt: skip

    def _check_margin(
        self, order: Order, before: Mapping[str, risk.Reach], after: Mapping[str, risk.Reach]
    ) -> str | None:
        buys_back = order.side is Side.BUY and after[order.symbol].most <= 0
        # Closing is always allowed, however little is left.
        return None if buys_back else self._check_equity(before, after)

    def _check_equity(
        self, before: Mapping[str, risk.Reach], after: Mapping[str, risk.Reach]
    ) -> str | None:
        used = sum(self._initial_margins(before).values(), ZERO)
        needed = sum(self._initial_margins(after).values(), ZERO)
        if needed <= used:
            return None
        equity = self.funds().equity
        if needed <= equity:
            return None
        return (
            f"Needs ${needed - used:,.0f} of margin, "
            f"but only ${max(equity - used, ZERO):,.0f} is available"
        )

    def _initial_margins(self, reach: Mapping[str, risk.Reach]) -> dict[str, Decimal]:
        """For each position, the most it could need if its open orders filled."""
        saved = self._margin_relief(reach)
        return {
            s: max(
                self._margin(s, r.least).initial - saved.get(s, ZERO),
                self._margin(s, max(r.most, ZERO)).initial,  # if short, `least` needs more
            )
            for s, r in reach.items()
        }

    def _margin_relief(self, reach: Mapping[str, risk.Reach]) -> dict[str, Decimal]:
        return margin.relief(reach, self.instruments, self.quotes, self.analytics)

    def margin_change(self, trades: Iterable[tuple[str, Decimal]]) -> Decimal:
        """How much more initial margin is needed once these have been traded, each a
        symbol and a signed quantity."""
        before = self._reach()
        after = self._reach_after(before, trades)
        return sum(self._initial_margins(after).values(), ZERO) - sum(
            self._initial_margins(before).values(), ZERO
        )

    @staticmethod
    def _reach_after(
        before: Mapping[str, risk.Reach], trades: Iterable[tuple[str, Decimal]]
    ) -> dict[str, risk.Reach]:
        """The same once these have filled, each a symbol and a signed quantity."""
        after = dict(before)
        for symbol, quantity in trades:
            r = after.get(symbol, risk.Reach(ZERO, ZERO))
            after[symbol] = risk.Reach(r.least + quantity, r.most + quantity)
        return after

    def _margin(self, symbol: str, quantity: Decimal) -> margin.Requirement:
        return margin.requirement(
            self.instruments[symbol], quantity, self.quotes, self.analytics
        )

    def _validate(self, order: Order) -> str | None:
        """Fill in a limit price given as a yield, and check the order's terms."""
        if self.kill_switch:
            return "Kill switch is on"
        instrument = self.instruments.get(order.symbol)
        if instrument is None:
            return "Unknown symbol"
        if instrument.asset_class not in self._venues:
            return f"No venue for {instrument.asset_class}"
        if closed := self._closed_reason(instrument):
            return closed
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

    def is_closed(self, symbol: str) -> bool:
        """Whether it can never trade again, having expired, matured or started."""
        instrument = self.instruments.get(symbol)
        return instrument is None or self._closed_reason(instrument) is not None

    def _closed_reason(self, i: Instrument) -> str | None:
        today = dates.trade_date()
        if i.expiry and i.expiry < today:
            return "Contract has expired"
        if i.maturity and i.maturity <= an.settle_date(i):
            return "Bond has matured"
        if i.start_date and i.start_date != dates.next_settlement_day(today):
            return "This repo has already started"
        return None

    def _reach(self, also: Iterable[Order] = ()) -> dict[str, risk.Reach]:
        """How far each position could go if open orders, and `also`, orders not
        yet entered, filled."""
        most = {s: p.quantity for s, p in self.positions.items()}
        least = dict(most)
        for order in (*self.open_orders(), *also):
            side = most if order.side.sign > 0 else least
            # Until an amendment is confirmed, either version could fill.
            quantity = max(order.quantity, order.amendment.quantity if order.amendment else ZERO)
            could_fill = max(quantity - order.filled_quantity, ZERO)
            side[order.symbol] = side.get(order.symbol, ZERO) + could_fill * order.side.sign
        return {
            s: risk.Reach(least.get(s, ZERO), most.get(s, ZERO)) for s in least.keys() | most.keys()
        }

    # --- Cash ---

    def unit_margin(self, symbol: str, direction: int) -> Decimal | None:
        """Initial margin for one unit, or None without a price."""
        if symbol not in self.analytics:
            return None
        return self._margin(symbol, Decimal(direction)).initial

    def transfer(self, amount: Decimal) -> Transfer:
        """Pay cash in, or take it out if negative."""
        if amount < 0 and -amount > (available := self.funds().available):
            raise TransferRefused(f"Only ${available:,.2f} is available to withdraw")
        return self._pay(amount, dates.trade_date())

    def _pay(self, amount: Decimal, on: date) -> Transfer:
        entry = Transfer(amount, on)
        with self._saving():
            self._post(entry)
        return entry

    def _paid_in(self) -> Decimal:
        return sum((t.amount for t in self.transfers), ZERO)

    def _interest_so_far(self) -> Decimal:
        return sum((i.amount for i in self.cash_interest), ZERO)

    def _interest_due(self, until: date) -> CashInterest | None:
        """Interest from the last day rolled to up to `until`."""
        cash = self._paid_in() + self._interest_so_far()
        for symbol, p in self.positions.items():
            mark = self.quotes[symbol].mid if p.quantity else None
            cash += p.cash(mark) * an.usd_rate(p.instrument.currency, self.quotes)

        # Newest first, and everything settles within days, so stop at old ones.
        long_settled = self.date - timedelta(days=14)
        waiting = [(t.trade_date, t.amount) for t in self.transfers if t.trade_date > self.date]
        for entry in itertools.chain(
            itertools.takewhile(lambda f: f.settle_date > long_settled, reversed(self.fills)),
            itertools.takewhile(lambda s: s.trade_date > long_settled, reversed(self.settlements)),
        ):
            settles = entry.settle_date or entry.trade_date
            if settles > self.date:
                waiting.append((settles, cash_moved(self.instruments[entry.symbol], entry)))

        def settled_on(night: date) -> Decimal:
            return cash - sum((amount for settles, amount in waiting if settles > night), ZERO)

        return interest.accrue(settled_on, self.date, until)

    def funds(self) -> margin.Funds:
        by_asset: dict[AssetClass, margin.ProductFunds] = {}

        def add(symbol: str, **amounts: Decimal) -> None:
            asset = self.instruments[symbol].asset_class
            so_far = by_asset.get(asset, margin.ProductFunds())
            by_asset[asset] = so_far + margin.ProductFunds(**amounts)

        saved = self._margin_relief(
            {s: risk.Reach(p.quantity, p.quantity) for s, p in self.positions.items()}
        )
        for symbol, p in self.positions.items():
            fx = an.usd_rate(p.instrument.currency, self.quotes)
            mark = self.quotes[symbol].mid if p.quantity else None
            add(
                symbol,
                cash=p.cash(mark) * fx,
                value=p.value(mark) * fx,
                maintenance=self._margin(symbol, p.quantity).maintenance - saved.get(symbol, ZERO),
            )
        for symbol, initial in self._initial_margins(self._reach()).items():
            add(symbol, initial=initial)
        due = self._interest_due(dates.add_trading_days(self.date, 1))
        return margin.funds(
            self._paid_in(), self._interest_so_far(), due.amount if due else ZERO, by_asset
        )

    # --- The calendar ---

    def roll(self, listed: Mapping[str, Instrument]) -> None:
        """Move to a new trade date: settle whatever fell due since the last one.

        Contracts settle at the last price seen. Safe to repeat: the new date is
        saved in the same transaction as everything it caused.
        """
        today = dates.trade_date()
        with self._saving():
            for symbol, instrument in listed.items():
                self.instruments[symbol] = instrument
            for order in self.open_orders():
                reason = self._closed_reason(self.instruments[order.symbol])
                day_over = today > self.date and order.time_in_force is TimeInForce.DAY
                if reason is None and day_over and not self._venue_for(order).ends_day_orders:
                    reason = "The trading day ended"
                if reason:
                    self.cancel(order.id, reason)
            # Stocks first: what they owe is for the nights until now, before options
            # that expire change how many are held.
            for position in sorted(
                self.positions.values(), key=lambda p: p.instrument.asset_class is not AssetClass.EQUITY
            ):
                if position.quantity:
                    for entry in self._due(position, today):
                        self._post(entry)
            if today > self.date and (earned := self._interest_due(today)):
                self._post(earned)
            if today > self.date:
                self.loss_stopped = False
            self.date = today
            self._new_settings["trade_date"] = today.isoformat()

        self.relist(listed)
        self.opening_mids = {s: q.mid for s, q in self.quotes.items()}

    def _due(self, position: Position, today: date) -> Iterator[Entry]:
        i, held = position.instrument, position.quantity

        def settlement(kind: SettlementKind, text: str, **amounts) -> Settlement:
            return Settlement(kind, i.symbol, held, today, text, **amounts)

        if i.asset_class is AssetClass.EQUITY:
            nights = (today - self.date).days
            fee = interest.short_fee(-held * self.quotes[i.symbol].mid, nights)
            if held < 0 and nights > 0 and fee:
                text = f"Borrowing the shares for {nights} night{'s' if nights > 1 else ''}"
                yield settlement(SettlementKind.SHORT_FEE, text, interest=-fee)

        elif i.asset_class is AssetClass.BOND:
            settles = dates.add_settlement_days(today, 1)
            before = dates.add_settlement_days(self.date, 1)
            for paid in an.pricing.coupon_dates(i.maturity, before, settles):
                yield settlement(
                    SettlementKind.COUPON,
                    f"{i.coupon.normalize():f}% coupon of {paid:%d %b %Y}",
                    interest=round(held * i.coupon / 200, 2),
                    settle_date=dates.next_settlement_day(paid),
                )
            if i.maturity <= settles:
                yield settlement(
                    SettlementKind.MATURITY,
                    "Repaid at face value",
                    price=Decimal(100),
                    settle_date=dates.next_settlement_day(i.maturity),
                )

        elif i.asset_class is AssetClass.REPO:
            if i.end_date <= dates.next_settlement_day(today):
                owed = round(-held * position.average_price * i.multiplier, 2)
                yield settlement(
                    SettlementKind.REPO_END,
                    "Cash repaid" if held > 0 else "Cash returned",
                    interest=owed,
                    price=position.average_price,
                    settle_date=i.end_date,
                )

        elif i.expiry is None or i.expiry >= today:
            return

        elif i.asset_class is AssetClass.OPTION:
            outcome = self._exercise(position)
            if outcome is None:
                yield settlement(SettlementKind.EXPIRY, "Expired worthless", price=ZERO)
                return
            kind, side, shares = outcome
            verb = "bought" if side is Side.BUY else "sold"
            # The premium is written off here, and its value moves into the
            # shares, which trade at the strike.
            yield settlement(
                kind, f"{shares:f} {i.underlying} {verb} at {i.strike:f}", price=ZERO
            )
            yield Fill(
                execution_id=f"{kind}-{i.symbol}",
                order_id="",
                symbol=i.underlying,
                side=side,
                quantity=shares,
                price=i.strike,
                commission=ZERO,
                venue="",
                settle_date=dates.add_settlement_days(i.expiry, 1),
            )

        else:
            last = self.quotes[i.symbol].mid
            yield settlement(SettlementKind.EXPIRY, f"Settled at {last:f}", price=last)

    def upcoming(self) -> list[Upcoming]:
        """What will happen by itself to the positions held now, soonest first."""
        found = []
        for symbol, position in self.positions.items():
            if position.quantity:
                found += self._upcoming(symbol, position)
        return sorted(found, key=lambda u: (u.date, u.symbol))

    def _upcoming(self, symbol: str, p: Position) -> Iterator[Upcoming]:
        i, held = p.instrument, p.quantity
        kinds = SettlementKind
        if i.asset_class is AssetClass.BOND:
            settled = dates.add_settlement_days(self.date, 1)
            paid = next(iter(an.pricing.coupon_dates(i.maturity, settled, i.maturity)), None)
            if paid:
                yield Upcoming(symbol, held, paid, kinds.COUPON, "", round(held * i.coupon / 200, 2))
            yield Upcoming(symbol, held, i.maturity, kinds.MATURITY, "Repaid at face value", held)
        elif i.asset_class is AssetClass.REPO:
            interest = round(-held * p.average_price * i.multiplier, 2)
            text = "You repay the cash" if held > 0 else "Your cash comes back"
            yield Upcoming(symbol, held, i.end_date, kinds.REPO_END, text, interest - held)
        elif i.asset_class is AssetClass.OPTION:
            if outcome := self._exercise(p):
                kind, side, shares = outcome
                verb = "buy" if side is Side.BUY else "sell"
                text = f"At today's price you {verb} {shares:f} {i.underlying} at {i.strike:f}"
                paid = -side.sign * shares * i.strike
                yield Upcoming(symbol, held, i.expiry, kind, text, paid)
            else:
                text = "Worthless at today's price"
                yield Upcoming(symbol, held, i.expiry, kinds.EXPIRY, text)
        elif i.expiry:
            yield Upcoming(symbol, held, i.expiry, kinds.EXPIRY, "Settles in cash at the last price")

    def _exercise(self, p: Position) -> tuple[SettlementKind, Side, Decimal] | None:
        """What an option turns into if it expires now: the kind of event, and the
        side and number of shares traded. None if it is worthless."""
        i, spot = p.instrument, self.quotes[p.instrument.underlying].mid
        is_call = i.right == "C"
        if (spot - i.strike if is_call else i.strike - spot) < Decimal("0.01"):
            return None
        kind = SettlementKind.EXERCISE if p.quantity > 0 else SettlementKind.ASSIGNMENT
        side = Side.BUY if (p.quantity > 0) == is_call else Side.SELL
        return kind, side, abs(p.quantity) * i.multiplier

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
                order.reason = self._cancel_reasons.pop(order.id, report.reason)
                self._record(order, OrderStatus.CANCELED, order.reason)
            case ReportKind.CANCEL_REJECTED:
                status = (
                    OrderStatus.PARTIALLY_FILLED if order.filled_quantity else OrderStatus.WORKING
                )
                self._record(order, status, f"Cancel rejected: {report.reason}")
            case ReportKind.AMENDED if order.amendment:
                terms, order.amendment = order.amendment, None
                for name, value in dataclasses.asdict(terms).items():
                    setattr(order, name, value)
                # It may have filled while the amendment was on its way, even beyond
                # the new quantity.
                order.quantity = max(order.quantity, order.filled_quantity)
                done = order.filled_quantity >= order.quantity
                level = order.limit_price or order.stop_price
                self._record(
                    order,
                    OrderStatus.FILLED if done else order.status,
                    f"Amended to {order.quantity:f}" + (f" at {level:f}" if level else ""),
                )
            case ReportKind.AMEND_REJECTED:
                order.amendment = None
                self._record(order, order.status, f"Amendment rejected: {report.reason}")
            case ReportKind.REJECTED:
                self._reject(order, report.reason)

    def _on_fill(self, order: Order, report: ExecutionReport) -> None:
        if (order.venue, report.execution_id) in self._executions:
            log.warning("Ignored duplicate execution %s", report.execution_id)
            return
        fill = self._make_fill(order, report)
        self._post(fill)

        already = order.average_price or ZERO
        total = order.filled_quantity + fill.quantity
        order.average_price = (
            already * order.filled_quantity + fill.price * fill.quantity
        ) / total
        order.filled_quantity = total
        order.cost_usd += self.cost_usd(
            order.symbol, order.side, fill.quantity, fill.price, order.arrival_price
        )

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

    def cost_usd(
        self, symbol: str, side: Side, quantity: Decimal, price: Decimal, arrival: Decimal | None
    ) -> Decimal:
        """What trading at `price` cost compared with the mid price on arrival."""
        i = self.instruments[symbol]
        fx = an.usd_rate(i.currency, self.quotes)
        if arrival is None or fx is None:
            return ZERO
        return round((price - arrival) * side.sign * quantity * i.multiplier * fx, 2)

    def _make_fill(self, order: Order, report: ExecutionReport) -> Fill:
        i = self.instruments[order.symbol]
        settle = an.settle_date(i)
        extra = {}
        if i.asset_class is AssetClass.BOND:
            extra["yield_pct"] = round(Decimal(an.yield_at(i, report.price)), 4)
            extra["accrued_interest"] = round(an.accrued_per_100(i) * report.quantity / 100, 2)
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
        if status.is_open:
            self._open[order.id] = order
        else:
            self._open.pop(order.id, None)
            order.amendment = None
        order.events.append(OrderEvent(now(), status, text))
        self._changed_orders[order.id] = order

    # --- Valuation ---

    def closed_trades(self) -> list[ClosedTrade]:
        return self._trades.closed(
            lambda currency: an.usd_rate(currency, self.quotes),
            lambda order_id: self.orders[order_id].note,
        )

    def costs(self) -> list[CostGroup]:
        return costs(
            self.orders.values(), self.fills, self.instruments,
            lambda currency: an.usd_rate(currency, self.quotes),
        )  # fmt: skip

    def position_views(self) -> list[PositionView]:
        views = []
        for symbol, p in self.positions.items():
            fx = an.usd_rate(p.instrument.currency, self.quotes)
            # Expired instruments have no quote, and nothing left to value.
            mark = self.quotes[symbol].mid if symbol in self.quotes else None
            values = self.analytics[symbol] if p.quantity else None
            views.append(
                PositionView(
                    symbol=symbol,
                    quantity=p.quantity,
                    average_price=p.average_price,
                    mark=mark,
                    unrealized=p.unrealized(mark) * fx if p.quantity else ZERO,
                    realized=p.realized * fx,
                    carry=p.carry() * fx,
                    commission=p.commission * fx,
                    exposure=p.quantity * values.exposure if values else ZERO,
                    stock_delta=p.quantity * values.stock_delta if values else ZERO,
                    dv01=p.quantity * values.dv01 if values else ZERO,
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
        carry = total(v.carry for v in views) + self._interest_so_far()
        commission = total(v.commission for v in views)
        repo = [v.exposure for v in views if is_repo(v)]
        return Account(
            net_pnl=unrealized + realized + carry - commission,
            unrealized=unrealized,
            realized=realized,
            carry=carry,
            commission=commission,
            gross_exposure=total(abs(v.exposure) for v in views if not is_repo(v)),
            net_dv01=total(v.dv01 for v in views),
            stock_delta=total(v.stock_delta for v in views),
            repo_borrowed=total(e for e in repo if e > 0),
            repo_lent=-total(e for e in repo if e < 0),
        )
