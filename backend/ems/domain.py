"""Core types. Money, prices and quantities are Decimal throughout."""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, Field, model_validator

ZERO = Decimal(0)
DEALER_VENUE = "SIM-DEALERS"  # where accepted dealer quotes trade


def now() -> datetime:
    return datetime.now(UTC)


class AssetClass(StrEnum):
    EQUITY = "EQUITY"
    OPTION = "OPTION"
    FUTURE = "FUTURE"
    BOND = "BOND"
    REPO = "REPO"
    YIELD = "YIELD"  # futures quoted directly in yield
    FX = "FX"


class Side(StrEnum):
    """For repo, the "price" is a rate: BUY borrows cash and pays the rate
    (a repo); SELL lends cash and receives it (a reverse repo)."""

    BUY = "BUY"
    SELL = "SELL"

    @property
    def sign(self) -> int:
        return 1 if self is Side.BUY else -1


def side_label(side: Side, asset: AssetClass | None) -> str:
    """What a side is called on screen."""
    if asset is AssetClass.REPO:
        return "Borrow" if side is Side.BUY else "Lend"
    return "Buy" if side is Side.BUY else "Sell"


class OrderType(StrEnum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP = "STOP"


class TimeInForce(StrEnum):
    GTC = "GTC"  # good till cancelled
    DAY = "DAY"  # cancelled when the trading day ends
    IOC = "IOC"  # fill what you can now, cancel the rest
    FOK = "FOK"  # fill all of it now, or none


class OrderStatus(StrEnum):
    PENDING_NEW = "PENDING_NEW"
    WORKING = "WORKING"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    PENDING_CANCEL = "PENDING_CANCEL"
    FILLED = "FILLED"
    CANCELED = "CANCELED"
    REJECTED = "REJECTED"

    @property
    def is_open(self) -> bool:
        return self not in (OrderStatus.FILLED, OrderStatus.CANCELED, OrderStatus.REJECTED)


@dataclass(frozen=True)
class Instrument:
    symbol: str
    name: str
    asset_class: AssetClass
    tick: Decimal
    lot: Decimal
    # Value of a 1.0 price move on a quantity of 1, in `currency`.
    multiplier: Decimal
    quantity_unit: str
    currency: str = "USD"
    expiry: date | None = None
    # Options
    underlying: str | None = None
    strike: Decimal | None = None
    right: str | None = None  # "C" or "P"
    # Bonds
    coupon: Decimal | None = None
    maturity: date | None = None
    tenor_years: int | None = None
    # Repo
    start_date: date | None = None
    end_date: date | None = None
    collateral: str | None = None
    haircut_pct: Decimal | None = None
    # USD gain per unit when yields fall by 1bp, where it is a contract constant.
    # Bond and repo DV01 are worked out from the time left instead.
    fixed_dv01: Decimal | None = None


@dataclass(frozen=True)
class Quote:
    symbol: str
    bid: Decimal
    ask: Decimal
    bid_size: Decimal
    ask_size: Decimal
    ts: datetime = field(default_factory=now)

    @property
    def mid(self) -> Decimal:
        return (self.bid + self.ask) / 2


@dataclass(frozen=True)
class Transfer:
    """Cash paid into the account, or taken out if negative."""

    amount: Decimal
    trade_date: date
    ts: datetime = field(default_factory=now)


@dataclass(frozen=True)
class CashInterest:
    amount: Decimal  # negative when charged
    trade_date: date  # the day it was added
    nights: int
    balance: Decimal  # the average it was worked out on
    ts: datetime = field(default_factory=now)


Amount = Annotated[Decimal, Field(gt=0, max_digits=20, decimal_places=10)]
Yield = Annotated[Decimal, Field(gt=-5, lt=50, decimal_places=6)]


class ExitLevels(BaseModel):
    """Where to close a position: a target, a stop or both. The stop is a fixed
    price, or follows the best price seen at a set distance."""

    take_profit: Amount | None = None
    stop_loss: Amount | None = None
    trail_by: Amount | None = None

    @model_validator(mode="after")
    def _levels_make_sense(self) -> Self:
        if not (self.take_profit or self.stop_loss or self.trail_by):
            raise ValueError("Give a profit target, a stop or both")
        if self.stop_loss and self.trail_by:
            raise ValueError("Give a fixed stop or a trailing one, not both")
        return self


class OrderRequest(BaseModel):
    client_order_id: str = Field(min_length=1, max_length=64)
    symbol: str
    side: Side
    type: OrderType
    quantity: Amount
    limit_price: Amount | None = None
    # Bonds only: a limit given as a yield, converted to a price on entry.
    limit_yield: Yield | None = None
    stop_price: Amount | None = None
    time_in_force: TimeInForce = TimeInForce.GTC
    # Protects whatever this order fills. Started by `AlgoManager.enter`.
    exit: ExitLevels | None = None

    @model_validator(mode="after")
    def _prices_match_type(self) -> Self:
        limits = (self.limit_price is not None) + (self.limit_yield is not None)
        if self.type is OrderType.LIMIT and limits != 1:
            raise ValueError("A limit order needs either a limit price or a limit yield")
        if self.type is not OrderType.LIMIT and limits:
            raise ValueError("Only limit orders take a limit")
        if (self.type is OrderType.STOP) != (self.stop_price is not None):
            raise ValueError("A stop price goes with a stop order, and only with one")
        rests = self.time_in_force in (TimeInForce.GTC, TimeInForce.DAY)
        if self.type is OrderType.STOP and not rests:
            raise ValueError("Stop orders must be GTC or DAY")
        return self


class AmendRequest(BaseModel):
    """New terms for a working order. Anything left out stays as it is."""

    quantity: Amount | None = None  # the new total, including what has filled
    limit_price: Amount | None = None
    limit_yield: Yield | None = None
    stop_price: Amount | None = None

    @model_validator(mode="after")
    def _one_limit(self) -> Self:
        if self.limit_price is not None and self.limit_yield is not None:
            raise ValueError("Give a limit price or a limit yield, not both")
        return self


@dataclass(frozen=True)
class Terms:
    """The parts of an order that can be amended."""

    quantity: Decimal
    limit_price: Decimal | None
    limit_yield: Decimal | None
    stop_price: Decimal | None


@dataclass(frozen=True)
class OrderEvent:
    ts: datetime
    status: OrderStatus
    text: str


@dataclass
class Order:
    id: str
    client_order_id: str
    symbol: str
    side: Side
    type: OrderType
    quantity: Decimal
    limit_price: Decimal | None
    limit_yield: Decimal | None
    stop_price: Decimal | None
    time_in_force: TimeInForce
    venue: str
    status: OrderStatus = OrderStatus.PENDING_NEW
    filled_quantity: Decimal = ZERO
    average_price: Decimal | None = None
    triggered: bool = False  # stop orders
    # The mid price when the order was entered, and what trading away from it has
    # cost in USD. A negative cost means the fills were better than arrival.
    arrival_price: Decimal | None = None
    cost_usd: Decimal = ZERO
    reason: str | None = None
    note: str = ""  # the user's own
    created_at: datetime = field(default_factory=now)
    events: list[OrderEvent] = field(default_factory=list)
    algo_id: str | None = None  # the algorithm that sent it, if any
    # New terms sent to the venue but not yet confirmed.
    amendment: Terms | None = None

    @property
    def remaining(self) -> Decimal:
        return max(self.quantity - self.filled_quantity, ZERO)


class ReportKind(StrEnum):
    ACCEPTED = "ACCEPTED"
    TRIGGERED = "TRIGGERED"
    FILL = "FILL"
    CANCELED = "CANCELED"
    CANCEL_REJECTED = "CANCEL_REJECTED"
    AMENDED = "AMENDED"
    AMEND_REJECTED = "AMEND_REJECTED"
    REJECTED = "REJECTED"


@dataclass(frozen=True)
class ExecutionReport:
    """What a venue tells the engine about an order."""

    kind: ReportKind
    order_id: str
    execution_id: str = ""  # fills only; unique per venue
    quantity: Decimal = ZERO
    price: Decimal = ZERO
    commission: Decimal = ZERO
    reason: str = ""


@dataclass(frozen=True)
class Fill:
    execution_id: str
    order_id: str
    symbol: str
    side: Side
    quantity: Decimal
    price: Decimal
    commission: Decimal
    venue: str
    settle_date: date
    ts: datetime = field(default_factory=now)
    yield_pct: Decimal | None = None  # bonds
    accrued_interest: Decimal | None = None  # bonds
    repo_interest: Decimal | None = None  # repo, due at end_date
    end_date: date | None = None  # repo


class SettlementKind(StrEnum):
    COUPON = "COUPON"
    MATURITY = "MATURITY"
    REPO_END = "REPO_END"
    EXPIRY = "EXPIRY"
    EXERCISE = "EXERCISE"
    ASSIGNMENT = "ASSIGNMENT"
    SHORT_FEE = "SHORT_FEE"


@dataclass(frozen=True)
class Settlement:
    """Something the calendar did to a position, rather than a trade."""

    kind: SettlementKind
    symbol: str
    quantity: Decimal  # the position it applied to
    trade_date: date
    text: str
    interest: Decimal = ZERO  # cash received, or paid if negative
    price: Decimal | None = None  # set when the position is closed, at this price
    settle_date: date | None = None  # when the cash moves, if not on trade_date
    ts: datetime = field(default_factory=now)
