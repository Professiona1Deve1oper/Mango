"""Interest on the cash balance, and the fee for borrowing shares.

It is charged, or paid, for every night on the cash that had settled by then.
Repo sits between the two rates: a cheaper way to borrow, against collateral, and
a better return on spare cash.
"""

from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal

from .domain import ZERO, CashInterest

BORROW_PCT = Decimal("5.5")
EARN_PCT = Decimal("3")
# To borrow shares that were sold short, on what they are worth. Typical of large
# stocks, which are easy to find. Shares that are not can cost far more.
SHORT_PCT = Decimal("0.3")
DAYS_IN_YEAR = 360  # as for repo


def short_fee(value: Decimal, nights: int) -> Decimal:
    """What it costs to stay short of shares worth `value`."""
    return round(value * SHORT_PCT / 100 / DAYS_IN_YEAR * nights, 2)


def accrue(settled_on: Callable[[date], Decimal], first: date, until: date) -> CashInterest | None:
    """Interest for the nights from `first` up to the morning of `until`."""
    nights = [first + timedelta(days=n) for n in range((until - first).days)]
    balances = [settled_on(night) for night in nights]
    amount = sum(
        (b * (EARN_PCT if b > 0 else BORROW_PCT) / 100 / DAYS_IN_YEAR for b in balances), ZERO
    )
    amount = round(amount, 2)
    if not amount:
        return None
    return CashInterest(amount, until, len(nights), round(sum(balances) / len(nights), 2))
