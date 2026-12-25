"""Average-cost position keeping, in the instrument's own currency."""

from dataclasses import dataclass
from decimal import Decimal

from .domain import ZERO, Fill, Instrument


@dataclass
class Position:
    instrument: Instrument
    quantity: Decimal = ZERO  # negative when short
    average_price: Decimal = ZERO
    realized: Decimal = ZERO
    commission: Decimal = ZERO

    def apply(self, fill: Fill) -> None:
        change = fill.quantity * fill.side.sign
        self.commission += fill.commission

        if self.quantity * change >= 0:  # opening or adding
            total = abs(self.quantity) + fill.quantity
            cost = self.average_price * abs(self.quantity) + fill.price * fill.quantity
            self.average_price = cost / total
            self.quantity += change
            return

        closed = min(abs(self.quantity), fill.quantity)
        direction = 1 if self.quantity > 0 else -1
        self.realized += (
            (fill.price - self.average_price) * closed * direction * self.instrument.multiplier
        )
        before = self.quantity
        self.quantity += change
        if self.quantity == 0:
            self.average_price = ZERO
        elif self.quantity * before < 0:  # flipped through zero
            self.average_price = fill.price

    def unrealized(self, mark: Decimal) -> Decimal:
        return (mark - self.average_price) * self.quantity * self.instrument.multiplier
