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

from pydantic import BaseModel, Field, TypeAdapter, model_validator

from .domain import ZERO, Amount, Order, OrderRequest, OrderType, Side, TimeInForce, now
from .engine import DuplicateOrder, Engine

log = logging.getLogger(__name__)


class Strategy(StrEnum):
    TWAP = "TWAP"  # equal slices, evenly spaced over a period
    ICEBERG = "ICEBERG"  # rests at a limit, showing only part of its size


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

    @model_validator(mode="after")
    def _parameters_match_strategy(self) -> Self:
        if self.strategy is Strategy.TWAP:
            if self.minutes is None or self.slices is None:
                raise ValueError("TWAP needs a duration and a number of slices")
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

    @property
    def ends_at(self) -> datetime | None:
        minutes = self.request.minutes
        return self.created_at + timedelta(minutes=minutes) if minutes else None


@dataclass(frozen=True)
class AlgoView:
    algo: Algo
    ends_at: datetime | None
    filled_quantity: Decimal
    average_price: Decimal | None
    child_orders: int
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

    def stop_interrupted(self) -> None:
        """After a restart, stop what was running instead of rushing to catch up."""
        self._finish_all(AlgoStatus.STOPPED, "The server restarted")

    def start(self, request: AlgoRequest) -> Algo:
        if known := self._by_client_id.get(request.client_order_id):
            if known.request != request:
                raise DuplicateOrder(request.client_order_id)
            return known
        instrument = self._engine.instruments.get(request.symbol)
        if instrument and (request.display_quantity or ZERO) % instrument.lot:
            raise AlgoRefused(f"Shown quantity must be a multiple of {instrument.lot:f}")
        if reason := self._engine.why_not(self._child_request(request, request.quantity)):
            raise AlgoRefused(reason)
        algo = Algo(
            f"A{next(self._ids):04d}",
            request,
            arrival_price=self._engine.quotes[request.symbol].mid,
        )
        self._algos[algo.id] = self._by_client_id[request.client_order_id] = algo
        self._save(algo)
        self._work(algo, algo.created_at)
        return algo

    def cancel(self, algo_id: str) -> Algo:
        algo = self._algos.get(algo_id)
        if algo is None:
            raise UnknownAlgo(algo_id)
        if algo.status is AlgoStatus.RUNNING:
            self._finish(algo, AlgoStatus.CANCELED, "Cancelled by user")
        return algo

    def cancel_all(self) -> None:
        self._finish_all(AlgoStatus.CANCELED, "Cancelled by user")

    def tick(self, at: datetime | None = None) -> None:
        for algo in self._running():
            try:
                self._work(algo, at or now())
            except Exception:
                log.exception("%s failed", algo.id)
                self._finish(algo, AlgoStatus.STOPPED, "Internal error")

    def views(self) -> list[AlgoView]:
        """Newest first."""
        views = []
        for algo in reversed(self._algos.values()):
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
                AlgoView(algo, algo.ends_at, filled, average, len(children), slippage)
            )
        return views

    def _running(self) -> list[Algo]:
        return [a for a in self._algos.values() if a.status is AlgoStatus.RUNNING]

    def _filled(self, algo: Algo) -> Decimal:
        return sum((o.filled_quantity for o in self._children[algo.id]), ZERO)

    def _work(self, algo: Algo, at: datetime) -> None:
        if self._stop_if_blocked(algo):
            return
        if algo.request.strategy is Strategy.TWAP:
            self._work_twap(algo, at)
        else:
            self._work_iceberg(algo)
        if algo.status is not AlgoStatus.RUNNING or self._stop_if_blocked(algo):
            return
        if self._filled(algo) >= algo.request.quantity:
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
            elif last.status == "CANCELED" and last.time_in_force is TimeInForce.GTC:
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
        if behind <= 0:
            return
        if r.limit_price is not None:
            quote = self._engine.quotes[r.symbol]
            touch = quote.ask if r.side is Side.BUY else quote.bid
            if (touch - r.limit_price) * r.side.sign > 0:
                return  # through our limit; try again on the next price
        self._send(algo, behind, TimeInForce.IOC)

    def _work_iceberg(self, algo: Algo) -> None:
        r = algo.request
        left = r.quantity - self._filled(algo)
        if left > 0 and not any(o.status.is_open for o in self._children[algo.id]):
            self._send(algo, min(left, r.display_quantity), TimeInForce.GTC)

    def _send(self, algo: Algo, quantity: Decimal, tif: TimeInForce) -> None:
        request = self._child_request(algo.request, quantity, tif)
        self._children[algo.id].append(self._engine.submit(request, algo_id=algo.id))

    @staticmethod
    def _child_request(
        r: AlgoRequest, quantity: Decimal, tif: TimeInForce = TimeInForce.GTC
    ) -> OrderRequest:
        return OrderRequest(
            client_order_id=uuid4().hex,
            symbol=r.symbol,
            side=r.side,
            type=OrderType.MARKET if r.limit_price is None else OrderType.LIMIT,
            quantity=quantity,
            limit_price=r.limit_price,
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
