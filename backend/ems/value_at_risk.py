"""How much the book could lose in a day, from thousands of made-up days.

Each day draws a move for everything the book depends on. Stocks move partly
together, and so do currencies against the dollar; yields, repo rates and oil move
on their own. Sizes are typical ones, set here, not measured from the market. Every
position is repriced, so the bend in options and bonds is included.
"""

import bisect
import math
import random
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache

from .analytics import Analytics
from .domain import AssetClass, Instrument, Quote
from .positions import Position
from .stress import Shock, change

DAYS = 5000
TRADING_DAYS = 252

# How much each moves in a typical year, in percent.
STOCKS_PCT = {
    "AAPL": 27, "AMZN": 30, "GOOGL": 29, "JPM": 24, "META": 35, "MSFT": 24, "NVDA": 45,
    "TSLA": 55, "XOM": 24, "IWM": 22, "QQQ": 20, "SPY": 16,
}  # fmt: skip
OTHER_STOCKS_PCT = 35
# How closely each follows the stock market. The rest is its own.
FOLLOWS_MARKET = {"SPY": 1.0, "QQQ": 0.95, "IWM": 0.9}
OTHERS_FOLLOW_MARKET = 0.65
CURRENCY_PCT = 8
FOLLOWS_DOLLAR = 0.7
CRUDE_PCT = 35
YIELDS_BP = 95
REPO_BP = 30
# Volatility tends to rise by about this many points for each percent stocks fall.
VOLATILITY_PER_PCT = 1

# Positions are priced at these moves, in daily standard deviations, and in between
# along straight lines, which is much quicker than pricing each day.
GRID = [n / 4 for n in range(-20, 21)]


@dataclass(frozen=True)
class ValueAtRisk:
    """Losses in USD, as positive numbers."""

    loss_95: Decimal  # not exceeded on 19 days in 20
    loss_99: Decimal  # not exceeded on 99 days in 100
    worst_days: Decimal  # the average over the worst day in 100
    by_asset: dict[AssetClass, Decimal]  # the 95% figure for each product alone


@dataclass(frozen=True)
class _Factor:
    """Something that moves: its name, its size in a day, and what it moves with."""

    name: str
    daily: float
    common: str = ""
    share: float = 0

    def shock(self, deviations: float) -> Shock:
        move = deviations * self.daily
        match self.common or self.name:
            case "market":
                return Shock(stocks_pct=move, volatility_points=-move * VOLATILITY_PER_PCT)
            case "dollar":
                return Shock(dollar_pct=move)
            case "crude":
                return Shock(crude_pct=move)
            case "yields":
                return Shock(yields_bp=move)
            case "repo":
                return Shock(repo_bp=move)
        raise ValueError(f"No shock for {self.name}")


def _factor(i: Instrument) -> _Factor:
    def daily(yearly: float) -> float:
        return yearly / math.sqrt(TRADING_DAYS)

    def stock(symbol: str) -> _Factor:
        return _Factor(
            symbol,
            daily(STOCKS_PCT.get(symbol, OTHER_STOCKS_PCT)),
            "market",
            FOLLOWS_MARKET.get(symbol, OTHERS_FOLLOW_MARKET),
        )

    match i.asset_class:
        case AssetClass.EQUITY:
            return stock(i.symbol)
        case AssetClass.OPTION:
            return stock(i.underlying)
        case AssetClass.FX:
            return _Factor(i.symbol, daily(CURRENCY_PCT), "dollar", FOLLOWS_DOLLAR)
        case AssetClass.REPO:
            return _Factor("repo", daily(REPO_BP))
        case AssetClass.FUTURE if i.symbol.startswith("ES"):
            return stock("SPY")
        case AssetClass.FUTURE if i.symbol.startswith("CL"):
            return _Factor("crude", daily(CRUDE_PCT))
    return _Factor("yields", daily(YIELDS_BP))


@lru_cache(maxsize=64)
def _draws(name: str) -> list[float]:
    # Always the same days, so the figure moves only when the book or prices do.
    gauss = random.Random(name).gauss
    return [gauss(0, 1) for _ in range(DAYS)]


def _moves(f: _Factor) -> list[float]:
    """The factor's move on each day, in standard deviations."""
    own = _draws(f.name)
    if not f.common:
        return own
    rest = math.sqrt(1 - f.share**2)
    return [f.share * c + rest * o for c, o in zip(_draws(f.common), own, strict=True)]


def _along(values: list[float], move: float) -> float:
    """What the grid says about a move, in a straight line between its points."""
    n = min(max(bisect.bisect_right(GRID, move), 1), len(GRID) - 1)
    share = (move - GRID[n - 1]) / (GRID[n] - GRID[n - 1])
    return values[n - 1] + share * (values[n] - values[n - 1])


def _loss(results: list[float], one_in: int) -> Decimal:
    return round(Decimal(max(-sorted(results)[len(results) // one_in], 0)), 2)


def run(
    positions: Iterable[Position], quotes: Mapping[str, Quote], analytics: Mapping[str, Analytics]
) -> ValueAtRisk:
    # What each factor does to each product, at each point of the grid.
    grids: dict[tuple[_Factor, AssetClass], list[float]] = {}
    for p in positions:
        if not p.quantity:
            continue
        factor = _factor(p.instrument)
        grid = grids.setdefault((factor, p.instrument.asset_class), [0.0] * len(GRID))
        for n, deviations in enumerate(GRID):
            grid[n] += float(change(p, factor.shock(deviations), quotes, analytics))

    days: dict[AssetClass, list[float]] = {}
    for (factor, asset), grid in grids.items():
        so_far = days.get(asset, [0.0] * DAYS)
        days[asset] = [
            total + _along(grid, move) for total, move in zip(so_far, _moves(factor), strict=True)
        ]
    book = [sum(results) for results in zip(*days.values(), strict=True)] or [0.0] * DAYS
    worst = sorted(book)[: DAYS // 100]
    return ValueAtRisk(
        loss_95=_loss(book, 20),
        loss_99=_loss(book, 100),
        worst_days=round(Decimal(max(-sum(worst) / len(worst), 0)), 2),
        by_asset={asset: _loss(results, 20) for asset, results in days.items()},
    )
