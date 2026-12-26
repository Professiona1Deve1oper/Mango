"""The contract between the engine and anywhere orders are sent."""

from collections.abc import Callable
from typing import Protocol

from ..domain import ExecutionReport, Order

ReportHandler = Callable[[ExecutionReport], None]


class Venue(Protocol):
    """Implement this to connect a real broker or exchange.

    Neither method may block: queue the network call and return. Everything
    that happens to an order afterwards is delivered to the report handler, on
    the event loop thread, whenever it arrives.
    """

    name: str
    # Whether it cancels DAY orders by itself. If not, Mango does it at the roll.
    ends_day_orders: bool
    # Whether orders fill before `submit` returns, up to `fillable`. Orders in several
    # instruments can then be filled together. Without it, `fillable` is not needed.
    fills_at_once: bool

    def connect(self, on_report: ReportHandler) -> None: ...

    def submit(self, order: Order) -> None:
        """Send an order. Raise only if it was definitely not sent."""

    def cancel(self, order: Order) -> None:
        """Ask to cancel. The answer is a CANCELED or CANCEL_REJECTED report."""

    def amend(self, order: Order) -> None:
        """Ask to change to `order.amendment`. Answered by AMENDED or AMEND_REJECTED."""

    def restore(self, order: Order) -> None:
        """Pick up an order that was open when the server last stopped.

        Report anything that happened to it since. Its status may be PENDING_NEW
        or PENDING_CANCEL, or it may have an amendment, if the server stopped
        before an answer arrived.
        """
