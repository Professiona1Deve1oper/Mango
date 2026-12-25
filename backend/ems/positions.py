"""Average-cost position keeping, in the instrument's own currency.

Bond prices exclude accrued interest and repo has no price at all, so interest
is kept apart from price gains, as carry.
"""

from dataclasses import dataclass
from decimal import Decimal

from . import analytics
from .domain import ZERO, AssetClass, Fill, Instrument, Settlement

# Nothing is paid for these up front. Gains and losses go straight to cash.
PAID_AS_IT_MOVES = (AssetClass.FUTURE, AssetClass.YIELD, AssetClass.FX)



def cash_moved(i: Instrument, entry: Fill | Settlement) -> Decimal:
    """What one trade or event adds to cash on the day it settles.

    Zero for products that pay as they move, which have no settlement to wait for.
    """
    if i.asset_class in PAID_AS_IT_MOVES:
        return ZERO
    is_repo = i.asset_class is AssetClass.REPO
    if isinstance(entry, Fill):
        principal = -entry.quantity * (-1 if is_repo else entry.price * i.multiplier)
        return (principal - (entry.accrued_interest or ZERO)) * entry.side.sign - entry.commission
    if entry.price is None:
        return entry.interest
    return entry.quantity * (-1 if is_repo else entry.price * i.multiplier) + entry.interest


@dataclass
class Position:
    instrument: Instrument
    quantity: Decimal = ZERO  # negative when short
    average_price: Decimal = ZERO
    realized: Decimal = ZERO
    commission: Decimal = ZERO
    interest: Decimal = ZERO  # interest cash received less paid

    def apply(self, fill: Fill) -> None:
        change = fill.quantity * fill.side.sign
        self.commission += fill.commission
        self.interest -= (fill.accrued_interest or ZERO) * fill.side.sign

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

    def settle(self, settlement: Settlement) -> None:
        self.interest += settlement.interest
        if settlement.price is not None:  # closes the position
            self.realized += (
                (settlement.price - self.average_price)
                * self.quantity
                * self.instrument.multiplier
            )
            self.quantity = self.average_price = ZERO

    def unrealized(self, mark: Decimal) -> Decimal:
        i = self.instrument
        multiplier = i.multiplier
        if i.asset_class is AssetClass.REPO:
            # A rate change only matters for the days that are left.
            multiplier = analytics.repo_year_fraction_left(i) / 100
        return (mark - self.average_price) * self.quantity * multiplier

    def carry(self) -> Decimal:
        """Interest earned less paid, including what has accrued but not settled."""
        return self.interest + self.accrued()

    def accrued(self) -> Decimal:
        i = self.instrument
        if self.quantity and i.asset_class is AssetClass.BOND:
            return self.quantity * analytics.accrued_per_100(i) / 100
        if i.asset_class is AssetClass.REPO:
            elapsed = i.multiplier - analytics.repo_year_fraction_left(i) / 100
            return -self.quantity * self.average_price * elapsed
        return ZERO

    # Cash and value always add up to the position's net P&L. Trades count on the
    # day they are made, not the day they settle.

    def cash(self, mark: Decimal | None) -> Decimal:
        """What trading this has added to the cash balance."""
        i = self.instrument
        settled = self.realized + self.interest - self.commission
        if not self.quantity:
            return settled
        if i.asset_class in PAID_AS_IT_MOVES:
            return settled + self.unrealized(mark)
        if i.asset_class is AssetClass.REPO:
            return settled + self.quantity
        return settled - self.quantity * self.average_price * i.multiplier

    def value(self, mark: Decimal | None) -> Decimal:
        """What the position is worth as an asset, negative for a debt."""
        i = self.instrument
        if not self.quantity or i.asset_class in PAID_AS_IT_MOVES:
            return ZERO
        if i.asset_class is AssetClass.REPO:
            return self.unrealized(mark) + self.accrued() - self.quantity
        return self.quantity * mark * i.multiplier + self.accrued()
