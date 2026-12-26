"""What the book would make or lose if the market moved.

Every position is repriced in full, so option and bond curvature is included.
The 10-year note future is the exception: it moves by its fixed DV01.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated

from pydantic import Field

from . import analytics as an
from . import pricing
from .domain import ZERO, AssetClass, Instrument, Quote
from .positions import Position

Percent = Annotated[float, Field(ge=-95, le=500)]


@dataclass(frozen=True)
class Shock:
    stocks_pct: Percent = 0
    volatility_points: Annotated[float, Field(ge=-100, le=300)] = 0
    yields_bp: Annotated[float, Field(ge=-1000, le=2000)] = 0  # all of them alike
    # How much more 10-year yields and longer ones rise than 2-year ones, on top of that.
    # Half of it is a rise in long yields, and half a fall in short ones.
    steepen_bp: Annotated[float, Field(ge=-1000, le=1000)] = 0
    repo_bp: Annotated[float, Field(ge=-1000, le=2000)] = 0
    crude_pct: Percent = 0
    dollar_pct: Percent = 0  # positive: the dollar buys more foreign currency

    def yield_move(self, years: float) -> float:
        """In basis points, for a yield with this long to run."""
        along = (min(max(years, 2), 10) - 2) / 8  # 0 at two years, 1 at ten
        return self.yields_bp + self.steepen_bp * (along - 0.5)


SCENARIOS = {
    "Stock sell-off": Shock(stocks_pct=-10, volatility_points=10),
    "Stock rally": Shock(stocks_pct=10, volatility_points=-4),
    "Yields up 1%": Shock(yields_bp=100),
    "Yields down 1%": Shock(yields_bp=-100),
    "Long yields up, short down": Shock(steepen_bp=100),
    "Short yields up, long down": Shock(steepen_bp=-100),
    "Repo squeeze": Shock(repo_bp=150),
    "Oil down 30%": Shock(crude_pct=-30),
    "Dollar up 10%": Shock(dollar_pct=10),
    "Crisis": Shock(
        stocks_pct=-25, volatility_points=30, yields_bp=-100, repo_bp=100, crude_pct=-40,
        dollar_pct=8,
    ),  # fmt: skip
}


@dataclass(frozen=True)
class StressResult:
    name: str
    shock: Shock
    total: Decimal
    by_asset: dict[AssetClass, Decimal]


def _shocked_price(
    i: Instrument,
    shock: Shock,
    quotes: Mapping[str, Quote],
    analytics: Mapping[str, an.Analytics],
) -> float:
    price = float(quotes[i.symbol].mid)
    stocks = 1 + shock.stocks_pct / 100
    match i.asset_class:
        case AssetClass.EQUITY:
            return price * stocks
        case AssetClass.OPTION:
            vol = max(analytics[i.symbol].implied_vol + shock.volatility_points, 1) / 100
            spot = float(quotes[i.underlying].mid) * stocks
            return pricing.option_value(
                i.right, spot, float(i.strike), an.years_to(i.expiry), an.RISK_FREE_RATE, vol
            ).price
        case AssetClass.BOND:
            yield_pct = analytics[i.symbol].yield_pct
            if yield_pct is None:  # about to be repaid
                return price
            settle = an.settle_date(i)
            moved = shock.yield_move((i.maturity - settle).days / 365.25)
            return pricing.bond_price(
                float(i.coupon), i.maturity, settle, yield_pct + moved / 100
            )
        case AssetClass.YIELD:
            return price + shock.yield_move(10) / 100
        case AssetClass.REPO:
            return price + shock.repo_bp / 100
        case AssetClass.FX:
            dollar = 1 + shock.dollar_pct / 100
            return price * dollar if i.symbol.startswith("USD/") else price / dollar
        case AssetClass.FUTURE:
            if i.fixed_dv01 is not None:
                return price - shock.yield_move(10) * float(i.fixed_dv01 / i.multiplier)
            return price * (stocks if i.symbol.startswith("ES") else 1 + shock.crude_pct / 100)
    raise ValueError(f"No stress model for {i.symbol}")


def change(
    p: Position,
    shock: Shock,
    quotes: Mapping[str, Quote],
    analytics: Mapping[str, an.Analytics],
) -> Decimal:
    """What the shock would add to a position's result, in USD."""
    i = p.instrument
    price = Decimal(_shocked_price(i, shock, quotes, analytics))
    fx = an.usd_rate(i.currency, quotes)
    if i.currency != "USD":
        fx /= Decimal(1 + shock.dollar_pct / 100)
    return (p.unrealized(price) - p.unrealized(quotes[i.symbol].mid)) * fx


def run(
    name: str,
    shock: Shock,
    positions: Iterable[Position],
    quotes: Mapping[str, Quote],
    analytics: Mapping[str, an.Analytics],
) -> StressResult:
    by_asset: dict[AssetClass, Decimal] = {}
    for p in positions:
        if not p.quantity:
            continue
        asset = p.instrument.asset_class
        by_asset[asset] = by_asset.get(asset, ZERO) + change(p, shock, quotes, analytics)
    return StressResult(name, shock, sum(by_asset.values(), ZERO), by_asset)
