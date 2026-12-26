"""Requests for quotes: ask dealers for a price in the full size, then pick one.

This is how most bonds and repo trade. The dealers here are simulated. Requests
last seconds, so they are not saved; the orders they lead to are.
"""

import itertools
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from enum import StrEnum
from uuid import uuid4

from pydantic import BaseModel

from .domain import (
    DEALER_VENUE,
    Amount,
    AssetClass,
    ExecutionReport,
    Order,
    OrderRequest,
    OrderType,
    ReportKind,
    Side,
    TimeInForce,
    now,
)
from .engine import Engine
from .venues import ReportHandler

DEALERS = ("Dealer A", "Dealer B", "Dealer C", "Dealer D", "Dealer E")
CHANCE_OF_ANSWER = 0.85
SLOWEST_ANSWER = 3.0  # seconds
QUOTE_LASTS = timedelta(seconds=10)
REQUEST_LASTS = timedelta(seconds=20)
KEPT = 20

# Size, in the instrument's quantity, that costs one more tick.
SIZE_PER_TICK = {AssetClass.BOND: Decimal(10_000_000), AssetClass.REPO: Decimal(50_000_000)}


class RfqRequest(BaseModel):
    symbol: str
    side: Side
    quantity: Amount


class RfqStatus(StrEnum):
    OPEN = "OPEN"
    TRADED = "TRADED"
    REJECTED = "REJECTED"  # a risk check stopped the trade
    EXPIRED = "EXPIRED"
    CANCELED = "CANCELED"


@dataclass(frozen=True)
class DealerQuote:
    dealer: str
    price: Decimal
    expires_at: datetime


@dataclass
class Rfq:
    id: str
    request: RfqRequest
    expires_at: datetime
    status: RfqStatus = RfqStatus.OPEN
    quotes: list[DealerQuote] = field(default_factory=list)  # best first
    order_id: str | None = None


class RfqRefused(Exception):
    pass


class UnknownRfq(Exception):
    pass


class DealerVenue:
    """Fills an order in full at the price the dealer quoted."""

    name = DEALER_VENUE
    ends_day_orders = False

    def connect(self, on_report: ReportHandler) -> None:
        self._report = on_report

    def submit(self, order: Order) -> None:
        self._report(ExecutionReport(ReportKind.ACCEPTED, order.id))
        self._report(
            ExecutionReport(
                ReportKind.FILL,
                order.id,
                execution_id=uuid4().hex,
                quantity=order.quantity,
                price=order.limit_price,
            )
        )

    def cancel(self, order: Order) -> None:
        self._report(ExecutionReport(ReportKind.CANCEL_REJECTED, order.id, reason="Too late"))

    def amend(self, order: Order) -> None:
        self._report(ExecutionReport(ReportKind.AMEND_REJECTED, order.id, reason="Too late"))

    def restore(self, order: Order) -> None:
        self._report(
            ExecutionReport(ReportKind.CANCELED, order.id, reason="The dealer's quote lapsed")
        )


class RfqDesk:
    def __init__(self, engine: Engine, seed: int | None = None):
        self._engine = engine
        self._venue = DealerVenue()
        engine.add_venue(self._venue)
        self._random = random.Random(seed)
        self._ids = itertools.count(1)
        self._rfqs: dict[str, Rfq] = {}
        self._answers: dict[str, list[tuple[datetime, str]]] = {}  # still to come

    def ask(self, request: RfqRequest, at: datetime | None = None) -> Rfq:
        at = at or now()
        instrument = self._engine.instruments.get(request.symbol)
        if instrument and instrument.asset_class not in SIZE_PER_TICK:
            raise RfqRefused("Dealers only quote bonds and repo")
        if reason := self._engine.why_not(self._order(request)):
            raise RfqRefused(reason)
        rfq = Rfq(f"Q{next(self._ids):04d}", request, at + REQUEST_LASTS)
        self._rfqs[rfq.id] = rfq
        self._answers[rfq.id] = [
            (at + timedelta(seconds=self._random.uniform(0.3, SLOWEST_ANSWER)), dealer)
            for dealer in DEALERS
            if self._random.random() < CHANCE_OF_ANSWER
        ]
        for old in list(self._rfqs)[:-KEPT]:
            del self._rfqs[old]
            self._answers.pop(old, None)
        return rfq

    def accept(self, rfq_id: str, dealer: str, at: datetime | None = None) -> Order:
        rfq = self._get(rfq_id)
        if rfq.status is not RfqStatus.OPEN:
            raise RfqRefused(f"This request is already {rfq.status.lower()}")
        quote = next((q for q in rfq.quotes if q.dealer == dealer), None)
        if quote is None or quote.expires_at <= (at or now()):
            raise RfqRefused("That quote has expired")
        order = self._engine.submit(
            self._order(rfq.request, quote.price), venue=self._venue.name
        )
        rfq.status = RfqStatus.TRADED if order.filled_quantity else RfqStatus.REJECTED
        rfq.order_id = order.id
        return order

    def cancel(self, rfq_id: str) -> None:
        rfq = self._get(rfq_id)
        if rfq.status is RfqStatus.OPEN:
            rfq.status = RfqStatus.CANCELED

    def tick(self, at: datetime | None = None) -> None:
        at = at or now()
        for rfq in self._rfqs.values():
            if rfq.status is not RfqStatus.OPEN:
                continue
            rfq.quotes = [q for q in rfq.quotes if q.expires_at > at]
            # A new day can take a repo off the list while dealers are answering.
            if at >= rfq.expires_at or rfq.request.symbol not in self._engine.quotes:
                rfq.quotes = []
                rfq.status = RfqStatus.EXPIRED
                continue
            waiting = self._answers[rfq.id]
            for due, dealer in waiting:
                if due <= at:
                    price = self._price(rfq.request)
                    rfq.quotes.append(
                        DealerQuote(dealer, price, min(at + QUOTE_LASTS, rfq.expires_at))
                    )
            self._answers[rfq.id] = [a for a in waiting if a[0] > at]
            rfq.quotes.sort(key=lambda q: q.price * rfq.request.side.sign)

    def recent(self) -> list[Rfq]:
        """Newest first."""
        return list(self._rfqs.values())[::-1]

    def _get(self, rfq_id: str) -> Rfq:
        try:
            return self._rfqs[rfq_id]
        except KeyError:
            raise UnknownRfq(rfq_id) from None

    def _price(self, r: RfqRequest) -> Decimal:
        """Mid, plus a margin that grows with size and differs by dealer."""
        i = self._engine.instruments[r.symbol]
        ticks = Decimal(self._random.uniform(0, 1.5)) + r.quantity / SIZE_PER_TICK[i.asset_class]
        price = self._engine.quotes[r.symbol].mid / i.tick + ticks * r.side.sign
        rounding = ROUND_CEILING if r.side is Side.BUY else ROUND_FLOOR
        return max(price.to_integral_value(rounding), Decimal(1)) * i.tick

    @staticmethod
    def _order(r: RfqRequest, price: Decimal | None = None) -> OrderRequest:
        return OrderRequest(
            client_order_id=uuid4().hex,
            symbol=r.symbol,
            side=r.side,
            type=OrderType.LIMIT if price else OrderType.MARKET,
            quantity=r.quantity,
            limit_price=price,
            time_in_force=TimeInForce.FOK,
        )
