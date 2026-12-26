"""Orders at Alpaca.

Three rules keep Mango and Alpaca in step whatever goes wrong in between:

- Fills are read from the running total on each order, never counted as they
  happen, so one can be neither missed nor booked twice.
- An order's id at Alpaca follows from its id here, so after a lost answer or a
  restart Mango asks what became of it. It never sends an order twice.
- To amend, the order is cancelled, its fills are counted, and what is left is
  sent as a new order. Alpaca can replace an order in one step, but does not say
  how that counts shares that have already filled.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from decimal import Decimal

from ..domain import (
    ZERO,
    ExecutionReport,
    Order,
    OrderStatus,
    OrderType,
    ReportKind,
    Terms,
    TimeInForce,
)
from ..venues import ReportHandler
from .client import PAPER, AlpacaClient, AlpacaError, NotSent, Refused, Unanswered
from .symbols import is_option, to_alpaca

log = logging.getLogger(__name__)

RETRY_SECONDS = 0.5
SLOWEST_RETRY = 10
# After a lost answer, how long to wait for the order to turn up at Alpaca.
DOUBT_SECONDS = 10
CANCEL_PATIENCE = 30
# Alpaca has no immediate-or-cancel for options, so Mango cancels after this.
OPTION_IOC_SECONDS = 2

# States that an order never leaves, and why it ended.
FINAL = {
    "filled": "Alpaca reports it as filled",
    "canceled": "Cancelled by Alpaca",
    "expired": "Expired at Alpaca",
    "rejected": "Rejected by Alpaca",
    "replaced": "Changed at Alpaca, outside Mango",
    "gone": "Alpaca has no record of this order",  # Mango's own word, for a reset account
}


@dataclass(eq=False)
class _Working:
    order: Order
    # Held by whatever is changing the order. Polling leaves it alone meanwhile.
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    # Each amendment makes a new order at Alpaca.
    version: int = 0
    alpaca_id: str = ""
    # What earlier versions filled, and what that came to.
    filled_before: Decimal = ZERO
    spent_before: Decimal = ZERO
    cancel_at: float | None = None


async def _pauses() -> AsyncIterator[None]:
    """Wait a little longer each time round a loop."""
    pause = RETRY_SECONDS
    while True:
        yield
        await asyncio.sleep(pause)
        pause = min(pause * 1.5, SLOWEST_RETRY)


def _plain(value: Decimal) -> Decimal:
    """Without trailing zeros, or an exponent."""
    return Decimal(f"{value.normalize():f}")


def _filled(answer: dict) -> tuple[Decimal, Decimal]:
    """The quantity filled so far, and its total price."""
    quantity = Decimal(answer["filled_qty"] or 0)
    price = answer["filled_avg_price"]
    return (quantity, quantity * Decimal(price)) if quantity and price else (ZERO, ZERO)


class AlpacaVenue:
    name = "ALPACA-PAPER"
    ends_day_orders = True  # and one sent after the close is for the next day
    fills_at_once = False

    def __init__(self, client: AlpacaClient):
        self._client = client
        self.tag = ""
        self._report: ReportHandler = lambda report: None
        self._working: dict[str, _Working] = {}
        self._tasks: set[asyncio.Task] = set()
        self._running = False
        self._waiting: list[tuple[_Working, Callable[[_Working], Awaitable[None]]]] = []

    # --- What the engine calls. Each returns at once ---

    def connect(self, on_report: ReportHandler) -> None:
        self._report = on_report

    def submit(self, order: Order) -> None:
        self._track(order, self._submit)

    def restore(self, order: Order) -> None:
        self._track(order, self._restore)

    def cancel(self, order: Order) -> None:
        self._change(order, self._cancel, ReportKind.CANCEL_REJECTED)

    def amend(self, order: Order) -> None:
        self._change(order, self._amend, ReportKind.AMEND_REJECTED)

    def _track(self, order: Order, job: Callable[[_Working], Awaitable[None]]) -> None:
        w = self._working[order.id] = _Working(order)
        self._do(w, job)

    def _change(self, order, job, refusal: ReportKind) -> None:
        if w := self._working.get(order.id):
            self._do(w, job)
        else:
            self._send(refusal, order, reason="Alpaca is not working this order")

    # --- Running jobs ---

    def start(self) -> None:
        """Begin on what was asked for before the event loop was running."""
        self._running = True
        waiting, self._waiting = self._waiting, []
        for w, job in waiting:
            self._do(w, job)

    async def stop(self) -> None:
        """Drop everything. `restore` finds out what happened next time."""
        self._running = False
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def settle(self) -> None:
        """Wait for every job in progress. For tests."""
        while self._tasks:
            await asyncio.gather(*self._tasks)

    def _do(self, w: _Working, job: Callable[[_Working], Awaitable[None]]) -> None:
        """Run jobs on the same order one at a time, in the order they came."""
        if not self._running:
            self._waiting.append((w, job))
            return

        async def run() -> None:
            async with w.lock:
                try:
                    await job(w)
                except Exception:
                    log.exception("Alpaca %s failed for %s", job.__name__, w.order.id)

        task = asyncio.create_task(run())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    # --- Jobs ---

    async def _submit(self, w: _Working) -> None:
        o = w.order
        if o.status is OrderStatus.PENDING_CANCEL:
            self._finish(w, ReportKind.CANCELED, "Cancelled before it was sent")
            return
        if is_option(o.symbol) and o.time_in_force is TimeInForce.FOK:
            self._finish(w, ReportKind.REJECTED, "Alpaca does not take fill-or-kill for options")
            return
        terms = Terms(o.quantity, o.limit_price, o.limit_yield, o.stop_price)
        try:
            answer = await self._place(w, terms, o.quantity)
        except NotSent as error:
            self._finish(w, ReportKind.REJECTED, f"{error}, so it was not sent")
        except AlpacaError as error:
            self._finish(w, ReportKind.REJECTED, str(error))
        else:
            self._send(ReportKind.ACCEPTED, o)
            self._apply(w, answer)

    async def _cancel(self, w: _Working) -> None:
        if w.order.id not in self._working:
            return  # it finished while this waited its turn
        if reason := await self._withdraw(w):
            self._send(ReportKind.CANCEL_REJECTED, w.order, reason=reason)
        # Polling reports the cancel once Alpaca confirms it.

    async def _amend(self, w: _Working) -> None:
        o, terms = w.order, w.order.amendment
        if o.id not in self._working or terms is None:
            return
        if o.status is OrderStatus.PENDING_CANCEL:
            self._send(ReportKind.AMEND_REJECTED, o, reason="The order is being cancelled")
            return
        if reason := await self._withdraw(w):
            self._send(ReportKind.AMEND_REJECTED, o, reason=reason)
            return
        ended = await self._wait_until_final(w)
        self._book(w, ended)
        if not o.status.is_open:  # it filled first
            self._forget(w)
            return
        if ended["status"] != "canceled":
            self._finish(w, ReportKind.CANCELED, FINAL[ended["status"]])
            return
        if o.status is OrderStatus.PENDING_CANCEL:
            self._finish(w, ReportKind.CANCELED, "Cancelled by user")
            return

        quantity, spent = _filled(ended)
        w.filled_before += quantity
        w.spent_before += spent
        left = terms.quantity - w.filled_before
        if left <= 0:
            self._finish(w, ReportKind.AMENDED)
            return
        try:
            answer = await self._place(w, terms, left)
        except AlpacaError as error:
            self._finish(
                w, ReportKind.CANCELED,
                f"The original was cancelled, then the changed order was refused: {error}",
            )  # fmt: skip
            return
        self._send(ReportKind.AMENDED, o)
        self._apply(w, answer)

    async def _restore(self, w: _Working) -> None:
        o = w.order
        versions = []
        while found := await self._look_until_answered(self._id_for(o, len(versions) + 1)):
            versions.append(found)
        if not versions:
            # Never sent, or sent to an account that has since been reset. Too
            # much may have changed to send it now.
            if o.status is OrderStatus.PENDING_NEW:
                self._finish(w, ReportKind.REJECTED, "Mango stopped before this was sent")
            else:
                self._finish(w, ReportKind.CANCELED, FINAL["gone"])
            return

        *earlier, last = versions
        for answer in earlier:
            quantity, spent = _filled(answer)
            w.filled_before += quantity
            w.spent_before += spent
        w.version, w.alpaca_id = len(versions), last["id"]
        if o.status is OrderStatus.PENDING_NEW:
            self._send(ReportKind.ACCEPTED, o)
        if o.amendment:
            if self._matches(w, last, o.amendment):
                self._send(ReportKind.AMENDED, o)
            elif last["status"] in FINAL:
                self._book(w, last)
                self._finish(
                    w, ReportKind.CANCELED,
                    "Mango stopped while changing this, after the original was cancelled",
                )  # fmt: skip
                return
            else:
                await self._amend(w)
        self._apply(w, last)
        if o.status is OrderStatus.PENDING_CANCEL:
            await self._cancel(w)

    @staticmethod
    def _matches(w: _Working, answer: dict, terms: Terms) -> bool:
        def same(theirs: str | None, ours: Decimal | None) -> bool:
            return Decimal(theirs or 0) == (ours or 0)

        return (
            w.filled_before + Decimal(answer["qty"]) == terms.quantity
            and same(answer["limit_price"], terms.limit_price)
            and same(answer["stop_price"], terms.stop_price)
        )

    # --- Talking to Alpaca ---

    def _id_for(self, order: Order, version: int) -> str:
        return f"{self.tag}-{order.id}-{version}"

    async def _place(self, w: _Working, terms: Terms, quantity: Decimal) -> dict:
        """Send the next version. Raises only if it is certainly not at Alpaca."""
        o = w.order
        version = w.version + 1
        id = self._id_for(o, version)
        option = is_option(o.symbol)
        cancels_itself = option and o.time_in_force is TimeInForce.IOC
        body = {
            "symbol": to_alpaca(o.symbol),
            "qty": f"{quantity:f}",
            "side": o.side.lower(),
            "type": o.type.lower(),
            "time_in_force": "day" if cancels_itself else o.time_in_force.lower(),
            "client_order_id": id,
        }
        if o.type is OrderType.LIMIT:
            body["limit_price"] = f"{terms.limit_price:f}"
        if o.type is OrderType.STOP:
            body["stop_price"] = f"{terms.stop_price:f}"
        try:
            answer = await self._client.request("POST", PAPER, "/v2/orders", json=body)
        except Unanswered:
            log.warning("No answer about %s; asking Alpaca if it arrived", id)
            answer = await self._look_after_doubt(id)
            if answer is None:
                raise NotSent("Alpaca did not receive it") from None
        w.version, w.alpaca_id = version, answer["id"]
        if cancels_itself:
            w.cancel_at = time.monotonic() + OPTION_IOC_SECONDS
        return answer

    async def _look(self, id: str) -> dict | None:
        try:
            return await self._client.request(
                "GET", PAPER, "/v2/orders:by_client_order_id", params={"client_order_id": id}
            )
        except Refused as refused:
            if refused.status == 404:
                return None
            raise

    async def _look_until_answered(self, id: str) -> dict | None:
        async for _ in _pauses():
            try:
                return await self._look(id)
            except AlpacaError:
                pass  # shown on screen by the polling

    async def _look_after_doubt(self, id: str) -> dict | None:
        """An order may turn up late, so one missing answer does not settle it."""
        lost_at = time.monotonic()
        async for _ in _pauses():
            long_enough = time.monotonic() - lost_at >= DOUBT_SECONDS
            found = await self._look_until_answered(id)
            if found or long_enough:
                return found

    async def _fetch(self, w: _Working) -> dict:
        try:
            return await self._client.request(
                "GET", PAPER, f"/v2/orders/{w.alpaca_id}", routine=True
            )  # fmt: skip
        except Refused as refused:
            if refused.status != 404:
                raise
            return {
                "id": w.alpaca_id, "status": "gone", "filled_qty": "0", "filled_avg_price": None
            }  # fmt: skip

    async def _withdraw(self, w: _Working) -> str | None:
        """Ask Alpaca to cancel. Returns why not, if it will not."""
        give_up = time.monotonic() + CANCEL_PATIENCE
        async for _ in _pauses():
            try:
                await self._client.request("DELETE", PAPER, f"/v2/orders/{w.alpaca_id}")
                return None
            except Refused as refused:
                try:
                    status = (await self._fetch(w))["status"]
                except AlpacaError:
                    return str(refused)
                # Refused because it is over already, or on its way to being.
                over = status in FINAL or status == "pending_cancel"
                return None if over else str(refused)
            except AlpacaError as error:
                if time.monotonic() >= give_up:
                    return str(error)

    async def _wait_until_final(self, w: _Working) -> dict:
        async for _ in _pauses():
            try:
                answer = await self._fetch(w)
                if answer["status"] in FINAL:
                    return answer
                if answer["status"] != "pending_cancel":
                    await self._withdraw(w)  # in case Alpaca has lost the request
            except AlpacaError:
                pass

    async def poll(self) -> None:
        """Bring every working order up to date."""
        if not any(w.alpaca_id for w in self._working.values()):
            return
        listed = await self._client.request(
            "GET", PAPER, "/v2/orders", routine=True, params={"status": "open", "limit": 500}
        )
        answers = {answer["id"]: answer for answer in listed}
        for w in list(self._working.values()):
            if w.lock.locked() or not w.alpaca_id:
                continue
            if answer := answers.get(w.alpaca_id):
                self._apply(w, answer)
            else:  # just finished, or too new for the list
                async with w.lock:
                    if w.order.id in self._working:
                        self._apply(w, await self._fetch(w))
            if w.cancel_at and time.monotonic() >= w.cancel_at:
                if w.order.id in self._working and not w.lock.locked():
                    async with w.lock:
                        if await self._withdraw(w) is None:
                            w.cancel_at = None

    # --- Telling the engine ---

    def _apply(self, w: _Working, answer: dict) -> None:
        """Pass on what an answer from Alpaca says that the engine does not know."""
        if answer["id"] != w.alpaca_id or w.order.id not in self._working:
            return  # about an earlier version, or an order that has ended
        self._book(w, answer)
        status = answer["status"]
        if not w.order.status.is_open:
            self._forget(w)
        elif status == "rejected":
            self._finish(w, ReportKind.REJECTED, FINAL[status])
        elif status in FINAL:
            self._finish(w, ReportKind.CANCELED, self._why_ended(w.order, status))

    @staticmethod
    def _why_ended(order: Order, status: str) -> str:
        if status == "canceled":
            if order.status is OrderStatus.PENDING_CANCEL:
                return "Cancelled by user"
            if order.time_in_force is TimeInForce.IOC:
                return "Unfilled remainder of IOC order"
            if order.time_in_force is TimeInForce.FOK:
                return "Could not fill in full"
        return FINAL[status]

    def _book(self, w: _Working, answer: dict) -> None:
        o = w.order
        quantity, spent = _filled(answer)
        total = w.filled_before + quantity
        new = total - o.filled_quantity
        if new <= 0:
            return  # an answer can be older than what is already known
        already = o.filled_quantity * (o.average_price or ZERO)
        price = (w.spent_before + spent - already) / new
        self._send(
            ReportKind.FILL, o, quantity=_plain(new), price=_plain(round(price, 6)),
            execution_id=f"{self._id_for(o, w.version)}:{_plain(total)}",
        )  # fmt: skip

    def _finish(self, w: _Working, kind: ReportKind, reason: str = "") -> None:
        self._forget(w)
        self._send(kind, w.order, reason=reason)

    def _forget(self, w: _Working) -> None:
        self._working.pop(w.order.id, None)

    def _send(self, kind: ReportKind, order: Order, **details) -> None:
        self._report(ExecutionReport(kind, order.id, **details))
