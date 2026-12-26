"""How much equity each position ties up.

Initial margin is needed to open a position, and maintenance margin to keep it.
The rates are close to common US ones, but simplified: a real broker or exchange
sets its own and changes them often. Each position stands alone, except that a sold
option needs less when something held limits its loss (see `relief`).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from . import dates
from .analytics import Analytics
from .domain import ZERO, AssetClass, Instrument, Quote
from .interest import BORROW_PCT, EARN_PCT, SHORT_PCT
from .risk import Reach


def _pct(value: str) -> Decimal:
    return Decimal(value) / 100


@dataclass(frozen=True)
class Requirement:
    initial: Decimal = ZERO
    maintenance: Decimal = ZERO


# Shares of the position's full value: (initial, maintenance).
STOCK_LONG = _pct("50"), _pct("25")
STOCK_SHORT = _pct("50"), _pct("30")
FX = _pct("3"), _pct("2")
FUTURES = {
    "ES": (_pct("8"), _pct("7.2")),
    "CL": (_pct("10"), _pct("9")),
    "ZN": (_pct("2"), _pct("1.8")),
    "10Y": (_pct("10"), _pct("9")),
}
# Maintenance for Treasuries with up to this many years left.
BONDS = ((1, _pct("1")), (3, _pct("2")), (5, _pct("3")), (10, _pct("4")), (20, _pct("5")))
LONGEST_BONDS = _pct("6")
BOND_INITIAL = Decimal("1.25")  # times maintenance

# A short option needs 20% of the underlying, less what it is out of the money,
# and never under 10%.
OPTION_SHORT = _pct("20")
OPTION_SHORT_LEAST = _pct("10")


def _rates(i: Instrument, is_long: bool) -> tuple[Decimal, Decimal]:
    match i.asset_class:
        case AssetClass.EQUITY:
            return STOCK_LONG if is_long else STOCK_SHORT
        case AssetClass.FX:
            return FX
        case AssetClass.FUTURE | AssetClass.YIELD:
            return next(rates for root, rates in FUTURES.items() if i.symbol.startswith(root))
        case AssetClass.REPO:
            # How much more the collateral is worth than the cash.
            haircut = i.haircut_pct / 100
            return haircut / (1 - haircut), haircut / (1 - haircut)
        case AssetClass.BOND:
            years = (i.maturity - dates.trade_date()).days / 365.25
            rate = next((rate for limit, rate in BONDS if years <= limit), LONGEST_BONDS)
            return rate * BOND_INITIAL, rate
    raise ValueError(f"No margin rate for {i.symbol}")


def requirement(
    i: Instrument,
    quantity: Decimal,
    quotes: Mapping[str, Quote],
    analytics: Mapping[str, Analytics],
) -> Requirement:
    """In USD, for a position of `quantity`, negative when short."""
    if not quantity:
        return Requirement()
    size = abs(quantity)
    if i.asset_class is AssetClass.OPTION:
        if quantity > 0:
            # Paid for in full. The most it can lose is what it is worth now.
            needed = quotes[i.symbol].mid
        else:
            spot = quotes[i.underlying].mid
            is_call = i.right == "C"
            out_of_the_money = max(i.strike - spot if is_call else spot - i.strike, ZERO)
            needed = max(
                spot * OPTION_SHORT - out_of_the_money,
                (spot if is_call else i.strike) * OPTION_SHORT_LEAST,
            )
        needed *= size * i.multiplier
        return Requirement(needed, needed)
    value = size * analytics[i.symbol].exposure
    initial, maintenance = _rates(i, quantity > 0)
    return Requirement(value * initial, value * maintenance)


def relief(
    reach: Mapping[str, Reach],
    instruments: Mapping[str, Instrument],
    quotes: Mapping[str, Quote],
    analytics: Mapping[str, Analytics],
) -> dict[str, Decimal]:
    """How much less each sold option needs because of what covers it, in USD.

    Stock covers it completely: bought for a call, sold short for a put. A bought
    option of the same kind that lasts at least as long limits the loss to the gap
    between the strikes. Cover only counts if no working order could take it away.

    Taken in pairs, both halves of a condor would count, though only one can lose. So
    options that expire together never need more than the most they can lose together.
    """
    short: dict[str, Decimal] = {}
    cover: dict[str, Decimal] = {}
    for symbol, r in reach.items():
        i = instruments[symbol]
        if i.asset_class is AssetClass.OPTION and r.least < 0:
            short[symbol] = -r.least
        elif i.asset_class in (AssetClass.OPTION, AssetClass.EQUITY) and r.least > 0:
            cover[symbol] = r.least
        elif i.asset_class is AssetClass.EQUITY and r.most < 0:
            cover[symbol] = r.most
    pairs = []
    for s in short:
        option = instruments[s]
        alone = requirement(option, Decimal(-1), quotes, analytics).initial
        for c in cover:
            gap = _gap(option, instruments[c], cover[c])
            if gap is not None:
                # Buying it back is already taken off equity, at what it costs now.
                needed = max(gap - quotes[s].mid, ZERO) * option.multiplier
                if needed < alone:
                    pairs.append((alone - needed, s, c))
    saved: dict[str, Decimal] = {}
    lent: set[tuple[str, date]] = set()  # with an option that covers one of another expiry
    for saving, s, c in sorted(pairs, reverse=True):
        each = instruments[s].multiplier / instruments[c].multiplier  # 100 shares, or 1 option
        contracts = min(short[s], abs(cover[c]) // each)
        if contracts:
            short[s] -= contracts
            cover[c] -= contracts * each * (1 if cover[c] > 0 else -1)
            saved[s] = saved.get(s, ZERO) + saving * contracts
            if instruments[c].expiry not in (None, instruments[s].expiry):
                lent.add((instruments[c].underlying, instruments[c].expiry))

    groups: dict[tuple[str, date], dict[Instrument, Decimal]] = {}
    for symbol, r in reach.items():
        i = instruments[symbol]
        if i.asset_class is AssetClass.OPTION and r.least:
            groups.setdefault((i.underlying, i.expiry), {})[i] = r.least
    for key, held in groups.items():
        worst = _worst_at_expiry(held)
        if key in lent or worst is None:
            continue
        # From what they are worth now to the worst they could be. The bought ones are
        # counted in full already, so this is what is left for the sold ones.
        sold = {i: requirement(i, q, quotes, analytics).initial for i, q in held.items() if q < 0}
        owed = sum((-held[i] * quotes[i.symbol].mid * i.multiplier for i in sold), ZERO)
        most = max(-worst - owed, ZERO)
        extra = sum((alone - saved.get(i.symbol, ZERO) for i, alone in sold.items()), ZERO) - most
        for i, alone in sold.items():
            if extra <= 0:
                break
            before = saved.get(i.symbol, ZERO)
            saved[i.symbol] = min(before + extra, alone)
            extra -= saved[i.symbol] - before
    return saved


def _worst_at_expiry(held: Mapping[Instrument, Decimal]) -> Decimal | None:
    """The least these options could be worth when they all expire, or None if there
    is no limit to what they can lose."""
    if sum(q * i.multiplier for i, q in held.items() if i.right == "C") < 0:
        return None

    def worth(spot: Decimal) -> Decimal:
        return sum(
            (
                q * i.multiplier * max(spot - i.strike if i.right == "C" else i.strike - spot, ZERO)
                for i, q in held.items()
            ),
            ZERO,
        )

    # It changes direction only at the strikes.
    return min(worth(spot) for spot in (ZERO, *(i.strike for i in held)))


def _gap(sold: Instrument, held: Instrument, quantity: Decimal) -> Decimal | None:
    """The most a sold option can lose per share beyond what `held` makes, or None
    if that does not cover it."""
    is_call = sold.right == "C"
    if held.asset_class is AssetClass.EQUITY:
        covers = held.symbol == sold.underlying and (quantity > 0) == is_call
        return ZERO if covers else None
    if (held.underlying, held.right) != (sold.underlying, sold.right) or held.expiry < sold.expiry:
        return None
    return max(held.strike - sold.strike if is_call else sold.strike - held.strike, ZERO)


@dataclass(frozen=True)
class ProductFunds:
    """In USD. Cash and value add up to the product's net P&L."""

    cash: Decimal = ZERO  # what trading it has added to the cash balance
    value: Decimal = ZERO  # what the positions would fetch, less what they owe
    initial: Decimal = ZERO  # counting working orders as filled
    maintenance: Decimal = ZERO

    def __add__(self, other: "ProductFunds") -> "ProductFunds":
        return ProductFunds(
            self.cash + other.cash,
            self.value + other.value,
            self.initial + other.initial,
            self.maintenance + other.maintenance,
        )


@dataclass(frozen=True)
class Funds:
    paid_in: Decimal  # deposits less withdrawals
    interest: Decimal  # earned on cash so far, less what was charged
    next_interest: Decimal  # due when the next trading day starts, as things stand
    earn_pct: Decimal
    borrow_pct: Decimal
    short_pct: Decimal  # to borrow shares sold short
    cash: Decimal  # negative when borrowed from the broker
    equity: Decimal  # cash plus the value of everything held
    initial: Decimal
    maintenance: Decimal
    available: Decimal  # equity free for new positions, or to withdraw
    margin_call: bool
    by_asset: dict[AssetClass, ProductFunds]


def funds(
    paid_in: Decimal,
    interest: Decimal,
    next_interest: Decimal,
    by_asset: dict[AssetClass, ProductFunds],
) -> Funds:
    total = sum(by_asset.values(), ProductFunds())
    cash = paid_in + interest + total.cash
    equity = cash + total.value
    return Funds(
        paid_in=paid_in,
        interest=interest,
        next_interest=next_interest,
        earn_pct=EARN_PCT,
        borrow_pct=BORROW_PCT,
        short_pct=SHORT_PCT,
        cash=cash,
        equity=equity,
        initial=total.initial,
        maintenance=total.maintenance,
        available=max(equity - total.initial, ZERO),
        margin_call=equity < total.maintenance,
        by_asset=by_asset,
    )
