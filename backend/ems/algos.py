"""Execution algorithms: one parent order worked as many child orders.

Children go through the engine like any other order, so every risk check applies
to them. The parent is also checked at full size on entry, so splitting an
order is not a way around the order value limit.
"""

import itertools
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import ROUND_CEILING, Decimal
from enum import StrEnum
from typing import Annotated, Self
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, Field, TypeAdapter, model_validator

from .domain import (
    ZERO,
    Amount,
    AssetClass,
    ExitLevels,
    Order,
    OrderRequest,
    OrderType,
    Side,
    TimeInForce,
    now,
)
from .engine import LOSS_REASON, DuplicateOrder, Engine

log = logging.getLogger(__name__)


class Strategy(StrEnum):
    TWAP = "TWAP"  # equal slices, evenly spaced over a period
    ICEBERG = "ICEBERG"  # rests at a limit, showing only part of its size
    EXIT = "EXIT"  # closes a position at a profit target or a stop
    CLOSE = "CLOSE"  # closes a position now, in pieces if it is large
    WAIT = "WAIT"  # sends one order once a price is reached, or at a set time


CLOSING = (Strategy.EXIT, Strategy.CLOSE)
LASTING = (*CLOSING, Strategy.WAIT)  # those that carry on after a restart
SLOWEST_RETRY = 60  # seconds, when nothing is filling
# How long after its time an order may still go, in case Mango was not running.
LATEST_SEND = timedelta(minutes=5)


class AlgoStatus(StrEnum):
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    EXPIRED = "EXPIRED"  # ran out of time
    CANCELED = "CANCELED"  # by the user
    STOPPED = "STOPPED"  # by a failed check, the kill switch or a restart


class AlgoRequest(BaseModel):
    client_order_id: str = Field(min_length=1, max_length=64)
    strategy: Strategy
    symbol: str
    side: Side
    quantity: Amount
    limit_price: Amount | None = None
    # TWAP
    minutes: Annotated[float, Field(ge=0.1, le=480)] | None = None
    slices: Annotated[int, Field(ge=2, le=500)] | None = None
    # Iceberg
    display_quantity: Amount | None = None
    # Wait: for a time, or for the mid price of this instrument, often a different one
    when_time: AwareDatetime | None = None
    when_symbol: str | None = None
    when_price: Amount | None = None
    exit: ExitLevels | None = None  # for what the order it sends opens
    # Exit, as in ExitLevels
    take_profit: Amount | None = None
    stop_loss: Amount | None = None
    trail_by: Amount | None = None

    @model_validator(mode="after")
    def _parameters_match_strategy(self) -> Self:
        if self.exit and self.strategy is not Strategy.WAIT:
            raise ValueError("Only an order that waits can have an exit attached")
        if self.strategy is Strategy.TWAP:
            if self.minutes is None or self.slices is None:
                raise ValueError("TWAP needs a duration and a number of slices")
        elif self.strategy is Strategy.EXIT:
            ExitLevels(
                take_profit=self.take_profit, stop_loss=self.stop_loss, trail_by=self.trail_by
            )
            if self.limit_price:
                raise ValueError("An exit takes a profit target, not a limit price")
        elif self.strategy is Strategy.CLOSE:
            pass
        elif self.strategy is Strategy.WAIT:
            has_price = self.when_symbol is not None and self.when_price is not None
            has_part = self.when_symbol is not None or self.when_price is not None
            if has_part != has_price or has_price == (self.when_time is not None):
                raise ValueError("Give an instrument and a price to wait for, or a time")
        elif self.limit_price is None or self.display_quantity is None:
            raise ValueError("An iceberg needs a limit price and a quantity to show")
        elif self.display_quantity > self.quantity:
            raise ValueError("An iceberg cannot show more than its total")
        return self


@dataclass
class Algo:
    id: str
    request: AlgoRequest
    status: AlgoStatus = AlgoStatus.RUNNING
    reason: str | None = None
    created_at: datetime = field(default_factory=now)
    arrival_price: Decimal | None = None
    # Exits only
    best_price: Decimal | None = None  # most favourable price since the start
    triggered: bool = False  # the stop was reached
    # Waits only: until the price rises to the level, or falls to it
    rising: bool | None = None
    entry_id: str | None = None  # the order whose fills it protects, if it came with one

    @property
    def stop_price(self) -> Decimal | None:
        r = self.request
        if r.trail_by and self.best_price:
            return self.best_price + r.trail_by * r.side.sign
        return r.stop_loss

    @property
    def ends_at(self) -> datetime | None:
        minutes = self.request.minutes
        return self.created_at + timedelta(minutes=minutes) if minutes else None


@dataclass(frozen=True)
class AlgoView:
    algo: Algo
    quantity: Decimal  # what it has to fill
    ends_at: datetime | None
    filled_quantity: Decimal
    average_price: Decimal | None
    child_orders: int
    stop_price: Decimal | None  # exits: where the stop is now
    cost_usd: Decimal  # against the mid price when the algorithm started


class AlgoRefused(Exception):
    pass


class UnknownAlgo(Exception):
    pass


_algo = TypeAdapter(Algo)


class AlgoManager:
    def __init__(self, engine: Engine):
        self._engine = engine
        self._algos: dict[str, Algo] = {}
        self._by_client_id: dict[str, Algo] = {}
        self._children: defaultdict[str, list[Order]] = defaultdict(list)
        for body in engine.store.algos():
            algo = _algo.validate_json(body)
            self._algos[algo.id] = self._by_client_id[algo.request.client_order_id] = algo
        for order in engine.orders.values():
            if order.algo_id:
                self._children[order.algo_id].append(order)
        self._ids = itertools.count(len(self._algos) + 1)
        # Orders cancelled by their own algorithm, to be sent again differently.
        self._replaced: set[str] = set()
        # Orders with an exit attached that have not filled at all yet.
        self._entries: dict[str, Order] = {
            o.id: o for o in engine.orders.values()
            if engine.request_for(o).exit and self._exit_id(o) not in self._by_client_id
        }  # fmt: skip

    def stop_interrupted(self) -> None:
        """After a restart, stop what was running instead of rushing to catch up.

        Exits carry on: dropping someone's stop would be the greater surprise.
        """
        for algo in self._running():
            if algo.request.strategy not in LASTING:
                self._finish(algo, AlgoStatus.STOPPED, "The server restarted")

    def start(self, request: AlgoRequest) -> Algo:
        if known := self._by_client_id.get(request.client_order_id):
            if known.request != request:
                raise DuplicateOrder(request.client_order_id)
            return known
        instrument = self._engine.instruments.get(request.symbol)
        if instrument and (request.display_quantity or ZERO) % instrument.lot:
            raise AlgoRefused(f"Shown quantity must be a multiple of {instrument.lot:f}")
        if request.strategy in CLOSING:
            reason = self._why_not_exit(request)
        elif request.strategy is Strategy.WAIT:
            reason = self._why_not_wait(request)
        else:
            reason = self._engine.why_not(self._child_request(request, request.quantity))
        if reason:
            raise AlgoRefused(reason)
        return self._add(request)

    def _add(self, request: AlgoRequest, entry_id: str | None = None) -> Algo:
        algo = Algo(
            f"A{next(self._ids):04d}",
            request,
            arrival_price=self._engine.quotes[request.symbol].mid,
            entry_id=entry_id,
            triggered=request.strategy is Strategy.CLOSE,
        )
        if request.strategy is Strategy.WAIT:
            if request.when_symbol:
                algo.rising = request.when_price > self._engine.quotes[request.when_symbol].mid
            # Either may be off the list by the next start, and still need prices.
            instruments = self._engine.instruments
            self._engine.store.write(instruments=[instruments[s] for s in self._watched(request)])
        self._algos[algo.id] = self._by_client_id[request.client_order_id] = algo
        self._save(algo)
        self._work(algo, algo.created_at)
        return algo

    # --- Waiting for a price or a time ---

    @staticmethod
    def _watched(r: AlgoRequest) -> set[str]:
        """What it needs prices for."""
        return {r.symbol, r.when_symbol} - {None}

    def waiting_for(self) -> set[str]:
        """What has to have a price, so that waits can end."""
        waits = [a.request for a in self._running() if a.request.strategy is Strategy.WAIT]
        return {s for r in waits for s in self._watched(r)}

    def _why_not_wait(self, r: AlgoRequest) -> str | None:
        if r.when_time:
            if r.when_time <= now():
                return "That time has already passed"
        elif (quote := self._engine.quotes.get(r.when_symbol)) is None:
            return f"There is no price for {r.when_symbol}"
        elif quote.mid == r.when_price:
            return "The price is already there"
        i = self._engine.instruments.get(r.symbol)
        if i and r.limit_price and r.limit_price % i.tick:
            return f"The limit must be a multiple of {i.tick:f}"
        if r.exit:
            # Without a limit, what it will trade at is only known if it waits for its own price.
            entry = r.limit_price or (r.when_price if r.when_symbol == r.symbol else None)
            if reason := self._why_not_attach(r.symbol, r.side, r.exit, entry):
                return reason
        # Leaving out the limit, as it is meant for a different market than today's.
        # Everything is checked again when the order goes.
        at_market = r.model_copy(update={"limit_price": None})
        return self._engine.why_not(self._child_request(at_market, r.quantity))

    def _work_wait(self, algo: Algo, at: datetime) -> None:
        r = algo.request
        if self._children[algo.id]:
            return
        for symbol in self._watched(r):
            if self._engine.is_closed(symbol):
                self._finish(algo, AlgoStatus.EXPIRED, f"{symbol} can no longer trade")
                return
        quotes = self._engine.quotes
        if r.when_time and at > r.when_time + LATEST_SEND:
            self._finish(algo, AlgoStatus.EXPIRED, "Not sent. Mango was not running at that time")
            return
        if not self._watched(r) <= quotes.keys():
            return  # as after a start, until a broker's prices arrive
        if r.when_time:
            due = at >= r.when_time
        else:
            mid = quotes[r.when_symbol].mid
            due = mid >= r.when_price if algo.rising else mid <= r.when_price
        if due:
            # What it costs to trade counts from here, not from when the wait began.
            algo.arrival_price = quotes[r.symbol].mid
            self._save(algo)
            if r.exit:
                entry = r.limit_price or self._touch(r.symbol, r.side)
                if reason := self._why_not_attach(r.symbol, r.side, r.exit, entry):
                    self._finish(algo, AlgoStatus.STOPPED, f"Not sent. {reason}")
                    return
            self._send(algo, r.quantity, TimeInForce.GTC, exit=r.exit)

    # --- Exits attached to an order ---

    @staticmethod
    def _exit_id(entry: Order) -> str:
        return f"exit-{entry.id}"

    def enter(self, request: OrderRequest) -> Order:
        """Send an order, along with the exit attached to it, if any."""
        is_new = not self._engine.is_known(request.client_order_id)
        # An unknown instrument has no price, and the order itself will be rejected.
        if request.exit and is_new and request.symbol in self._engine.quotes:
            r = request
            entry = r.limit_price or r.stop_price or self._touch(r.symbol, r.side)
            if reason := self._why_not_attach(r.symbol, r.side, r.exit, entry):
                raise AlgoRefused(reason)
        order = self._engine.submit(request)
        if request.exit and is_new:
            self._protect(order)
        return order

    def _protect(self, order: Order) -> None:
        self._entries[order.id] = order
        self._start_exits()

    def _touch(self, symbol: str, side: Side) -> Decimal:
        """What it could trade at now."""
        quote = self._engine.quotes[symbol]
        return quote.ask if side is Side.BUY else quote.bid

    def _why_not_attach(
        self, symbol: str, side: Side, levels: ExitLevels, entry: Decimal | None
    ) -> str | None:
        """`entry` is the price the order may fill at, or None if nobody can say yet."""
        i = self._engine.instruments.get(symbol)
        if i is None:
            return None  # the order itself will be refused
        if i.asset_class is AssetClass.REPO:
            return "A repo cannot have a target or stop"
        if self._has_exit(symbol):
            return f"{symbol} already has an exit; cancel that one first"
        for level in (levels.take_profit, levels.stop_loss, levels.trail_by):
            if level is not None and level % i.tick:
                return f"Target and stop must be multiples of {i.tick:f}"
        sign = side.sign
        if entry is None:
            if levels.take_profit and levels.stop_loss and (
                (levels.take_profit - levels.stop_loss) * sign <= 0
            ):
                return f"The target must be {'above' if sign > 0 else 'below'} the stop"
            return None
        if levels.take_profit and (levels.take_profit - entry) * sign <= 0:
            return f"The target must be {'above' if sign > 0 else 'below'} {entry:f}"
        if levels.stop_loss and (entry - levels.stop_loss) * sign <= 0:
            return f"The stop must be {'below' if sign > 0 else 'above'} {entry:f}"
        return None

    def _start_exits(self) -> None:
        """Protect orders from their first fill."""
        for entry in list(self._entries.values()):
            if entry.filled_quantity:
                del self._entries[entry.id]
                self._add(
                    AlgoRequest(
                        client_order_id=self._exit_id(entry),
                        strategy=Strategy.EXIT,
                        symbol=entry.symbol,
                        side=Side.SELL if entry.side is Side.BUY else Side.BUY,
                        quantity=entry.quantity,
                        **self._engine.request_for(entry).exit.model_dump(),
                    ),
                    entry_id=entry.id,
                )
            elif not entry.status.is_open:
                del self._entries[entry.id]

    def _has_exit(self, symbol: str) -> bool:
        return any(e.symbol == symbol for e in self._entries.values()) or any(
            a.request.strategy in CLOSING and a.request.symbol == symbol
            for a in self._running()
        )

    def _entry(self, algo: Algo) -> Order | None:
        return self._engine.orders[algo.entry_id] if algo.entry_id else None

    def _total(self, algo: Algo) -> Decimal:
        """How much there is to fill. An attached exit follows what its order does."""
        if entry := self._entry(algo):
            return entry.quantity if entry.status.is_open else entry.filled_quantity
        return algo.request.quantity

    def cancel(self, algo_id: str) -> Algo:
        algo = self._algos.get(algo_id)
        if algo is None:
            raise UnknownAlgo(algo_id)
        if algo.status is AlgoStatus.RUNNING:
            self._finish(algo, AlgoStatus.CANCELED, "Cancelled by user")
        return algo

    def cancel_all(self) -> None:
        self._finish_all(AlgoStatus.CANCELED, "Cancelled by user")

    def stop_for_loss(self) -> None:
        """Stop those that are opening positions, now that only closing is allowed."""
        for algo in self._running():
            r = algo.request
            if r.strategy in CLOSING:
                continue
            if self._engine.is_opening(r.symbol, r.side, r.quantity - self._filled(algo)):
                self._finish(algo, AlgoStatus.STOPPED, LOSS_REASON)

    def close_all(self) -> list[str]:
        """Cancel everything working and close every position. Returns what is left
        open: repos, which end by themselves, and what can no longer trade."""
        if self._engine.kill_switch:
            raise AlgoRefused("Trading is stopped. Resume it first, then close")
        self._finish_all(AlgoStatus.CANCELED, "All positions are being closed")
        self._entries.clear()
        for order in self._engine.open_orders():
            self._engine.cancel(order.id, "All positions are being closed")
        left = []
        # What was sold first, as its cover can only go once it has.
        for symbol, position in sorted(
            self._engine.positions.items(), key=lambda item: item[1].quantity > 0
        ):
            if not position.quantity:
                continue
            is_repo = position.instrument.asset_class is AssetClass.REPO
            if is_repo or self._engine.is_closed(symbol) or symbol not in self._engine.quotes:
                left.append(symbol)
                continue
            algo = self._add(
                AlgoRequest(
                    client_order_id=uuid4().hex,
                    strategy=Strategy.CLOSE,
                    symbol=symbol,
                    side=Side.SELL if position.quantity > 0 else Side.BUY,
                    quantity=abs(position.quantity),
                )
            )
            self._work(algo, algo.created_at)
        return left

    def tick(self, at: datetime | None = None) -> None:
        self._start_exits()
        for algo in self._running():
            try:
                self._work(algo, at or now())
            except Exception:
                log.exception("%s failed", algo.id)
                self._finish(algo, AlgoStatus.STOPPED, "Internal error")

    def views(self, most: int = 100) -> list[AlgoView]:
        """Newest first, always including those still running."""
        views = []
        for n, algo in enumerate(reversed(self._algos.values())):
            if n >= most and algo.status is not AlgoStatus.RUNNING:
                continue
            children = self._children[algo.id]
            filled = self._filled(algo)
            cost = sum(
                (o.filled_quantity * o.average_price for o in children if o.average_price), ZERO
            )
            average = cost / filled if filled else None
            r = algo.request
            slippage = (
                self._engine.cost_usd(r.symbol, r.side, filled, average, algo.arrival_price)
                if filled
                else ZERO
            )
            views.append(
                AlgoView(algo, self._total(algo), algo.ends_at, filled, average, len(children), algo.stop_price, slippage)
            )
        return views

    def _running(self) -> list[Algo]:
        return [a for a in self._algos.values() if a.status is AlgoStatus.RUNNING]

    def _filled(self, algo: Algo) -> Decimal:
        return sum((o.filled_quantity for o in self._children[algo.id]), ZERO)

    def _work(self, algo: Algo, at: datetime) -> None:
        if self._stop_if_blocked(algo):
            return
        match algo.request.strategy:
            case Strategy.TWAP:
                self._work_twap(algo, at)
            case Strategy.ICEBERG:
                self._work_iceberg(algo)
            case Strategy.WAIT:
                self._work_wait(algo, at)
            case Strategy.EXIT | Strategy.CLOSE:
                self._work_exit(algo, at)
        if algo.status is not AlgoStatus.RUNNING or self._stop_if_blocked(algo):
            return
        if self._filled(algo) >= self._total(algo):
            self._finish(algo, AlgoStatus.COMPLETED)
        elif algo.ends_at and at >= algo.ends_at:
            left = algo.request.quantity - self._filled(algo)
            self._finish(algo, AlgoStatus.EXPIRED, f"Time is up with {left:f} unfilled")

    def _stop_if_blocked(self, algo: Algo) -> bool:
        if self._engine.kill_switch:
            self._finish(algo, AlgoStatus.STOPPED, "Trading was stopped")
        elif children := self._children[algo.id]:
            last = children[-1]
            if last.status == "REJECTED":
                self._finish(algo, AlgoStatus.STOPPED, f"{last.id} rejected: {last.reason}")
            elif (
                last.status == "CANCELED"
                and last.time_in_force is TimeInForce.GTC
                and last.id not in self._replaced
                and not algo.triggered
            ):
                self._finish(algo, AlgoStatus.STOPPED, f"{last.id} was cancelled")
        return algo.status is not AlgoStatus.RUNNING

    def _work_twap(self, algo: Algo, at: datetime) -> None:
        r = algo.request
        if any(o.status.is_open for o in self._children[algo.id]):
            return  # wait for the venue's answer to the last slice
        interval = timedelta(minutes=r.minutes) / r.slices
        due = min(int((at - algo.created_at) / interval) + 1, r.slices)
        lot = self._engine.instruments[r.symbol].lot
        target = (r.quantity * due / r.slices / lot).to_integral_value(ROUND_CEILING) * lot
        behind = min(target, r.quantity) - self._filled(algo)
        if behind <= 0 or self._should_wait(algo, at):
            return
        if r.limit_price is not None:
            touch = self._touch(r.symbol, r.side)
            if (touch - r.limit_price) * r.side.sign > 0:
                return  # through our limit; try again on the next price
        self._send(algo, behind, TimeInForce.IOC)

    def _should_wait(self, algo: Algo, at: datetime) -> bool:
        """Slow down when orders come back unfilled, as when the market is closed."""
        children = self._children[algo.id]
        unfilled = sum(
            1 for _ in itertools.takewhile(lambda o: not o.filled_quantity, reversed(children))
        )
        if not unfilled:
            return False
        pause = min(2 ** min(unfilled - 1, 10), SLOWEST_RETRY)
        return at < children[-1].events[-1].ts + timedelta(seconds=pause)

    def _work_iceberg(self, algo: Algo) -> None:
        r = algo.request
        left = r.quantity - self._filled(algo)
        if left > 0 and not any(o.status.is_open for o in self._children[algo.id]):
            self._send(algo, min(left, r.display_quantity), TimeInForce.GTC)

    # --- Exits ---

    def _closable(self, r: AlgoRequest) -> Decimal:
        """How much of the position this side would close."""
        position = self._engine.positions.get(r.symbol)
        return max(-position.quantity * r.side.sign, ZERO) if position else ZERO

    def _why_not_exit(self, r: AlgoRequest) -> str | None:
        if r.quantity > self._closable(r):
            return "That is more than the position"
        if self._has_exit(r.symbol):
            return "This position already has an exit; cancel that one first"
        first = min(r.quantity, self._engine.max_order_quantity(r.symbol))
        if reason := self._engine.why_not(self._child_request(r, first, limit=r.take_profit)):
            return reason
        return self._why_not_levels(r)

    def _why_not_levels(self, r: AlgoRequest) -> str | None:
        touch = self._touch(r.symbol, r.side)
        if r.stop_loss and (touch - r.stop_loss) * r.side.sign >= 0:
            return f"The stop would trigger at once; the price is {touch:f}"
        if r.take_profit and (r.take_profit - touch) * r.side.sign >= 0:
            return f"The target is already reached; the price is {touch:f}"
        return None

    def change_exit(self, algo_id: str, levels: ExitLevels) -> Algo:
        """Move the target or stop of a running exit, which protects throughout."""
        algo = self._algos.get(algo_id)
        if algo is None:
            raise UnknownAlgo(algo_id)
        if algo.request.strategy is not Strategy.EXIT:
            raise AlgoRefused("Only a target or stop can be changed")
        if algo.status is not AlgoStatus.RUNNING or algo.triggered:
            raise AlgoRefused("It is too late to change this one")
        tick = self._engine.instruments[algo.request.symbol].tick
        changes = levels.model_dump()
        if any(level is not None and level % tick for level in changes.values()):
            raise AlgoRefused(f"Target and stop must be multiples of {tick:f}")
        request = algo.request.model_copy(update=changes)
        if reason := self._why_not_levels(request):
            raise AlgoRefused(reason)
        if request.trail_by != algo.request.trail_by:
            algo.best_price = None  # a new distance counts from the price now
        algo.request = request
        self._save(algo)
        self._work(algo, now())
        return algo

    def _work_exit(self, algo: Algo, at: datetime) -> None:
        """Rest the target at the venue and watch the stop here.

        The two are never both live orders, so they cannot both fill.
        """
        r = algo.request
        entry = self._entry(algo)
        self._stop_opening(algo, entry)
        left = min(self._total(algo) - self._filled(algo), self._closable(r))
        resting = next((o for o in self._children[algo.id] if o.status.is_open), None)
        if left <= 0:
            if entry and entry.status.is_open:
                return  # it may still fill
            # Closed by this exit, by hand or by expiry. Leave nothing behind
            # that could open a new position.
            self._finish(
                algo,
                AlgoStatus.COMPLETED,
                None if self._filled(algo) >= self._total(algo) else "The position was already closed",
            )
            return

        touch = self._touch(r.symbol, r.side)
        if r.trail_by and (
            algo.best_price is None or (algo.best_price - touch) * r.side.sign > 0
        ):
            algo.best_price = touch
            self._save(algo)
        stop = algo.stop_price
        if not algo.triggered and stop is not None and (touch - stop) * r.side.sign >= 0:
            algo.triggered = True
            self._save(algo)
            self._stop_opening(algo, entry)

        wanted = min(left, self._engine.max_order_quantity(r.symbol))
        if resting and (
            algo.triggered
            or resting.remaining != wanted
            or resting.limit_price != r.take_profit
        ):
            self._replaced.add(resting.id)
            self._engine.cancel(resting.id)
            if resting.status.is_open:
                return  # wait until the venue confirms
            left = min(self._total(algo) - self._filled(algo), self._closable(r))
            wanted = min(left, wanted)
            resting = None
        if resting or wanted <= 0:
            return
        if algo.triggered:
            last = next(reversed(self._children[algo.id]), None)
            tried = last is not None and last.time_in_force is TimeInForce.IOC
            if not (tried and self._should_wait(algo, at)):
                self._send(algo, wanted, TimeInForce.IOC)
        elif r.take_profit:
            self._send(algo, wanted, TimeInForce.GTC, limit=r.take_profit)

    def _stop_opening(self, algo: Algo, entry: Order | None) -> None:
        """Once closing has begun, cancel what is left of the order that opened it."""
        if entry and entry.status.is_open and (algo.triggered or self._filled(algo)):
            self._engine.cancel(entry.id, f"{algo.id} is closing the position")

    def _send(
        self,
        algo: Algo,
        quantity: Decimal,
        tif: TimeInForce,
        limit: Decimal | None = None,
        exit: ExitLevels | None = None,
    ) -> None:
        request = self._child_request(algo.request, quantity, tif, limit)
        request.exit = exit
        order = self._engine.submit(request, algo_id=algo.id)
        self._children[algo.id].append(order)
        if exit:
            self._protect(order)

    @staticmethod
    def _child_request(
        r: AlgoRequest,
        quantity: Decimal,
        tif: TimeInForce = TimeInForce.GTC,
        limit: Decimal | None = None,
    ) -> OrderRequest:
        limit = limit or r.limit_price
        return OrderRequest(
            client_order_id=uuid4().hex,
            symbol=r.symbol,
            side=r.side,
            type=OrderType.MARKET if limit is None else OrderType.LIMIT,
            quantity=quantity,
            limit_price=limit,
            time_in_force=tif,
        )

    def _finish_all(self, status: AlgoStatus, reason: str) -> None:
        for algo in self._running():
            self._finish(algo, status, reason)

    def _finish(self, algo: Algo, status: AlgoStatus, reason: str | None = None) -> None:
        algo.status, algo.reason = status, reason
        self._save(algo)
        for order in self._children[algo.id]:
            if order.status.is_open:
                self._engine.cancel(order.id)

    def _save(self, algo: Algo) -> None:
        self._engine.store.save_algo(algo.id, _algo.dump_json(algo).decode())
