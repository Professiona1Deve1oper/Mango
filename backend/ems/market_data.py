"""A simulated market.

A few drivers move at random (stocks, crude, FX, the yield curve, repo rates)
and everything else is derived from them, so an option follows its stock and a
bond, the 10-year future and the yield future all follow the same curve.
"""

import json
import math
import random
from collections.abc import Iterable, Mapping, Set
from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from . import dates, pricing
from .analytics import RISK_FREE_RATE, years_to
from .domain import AssetClass, Instrument, Quote
from .instruments import START_PRICES, START_YIELDS, STOCKS

STEP_VOL = {"AAPL": 2e-4, "AMZN": 2e-4, "GOOGL": 2e-4, "JPM": 1.5e-4, "META": 2.5e-4,
            "MSFT": 2e-4, "NVDA": 3.5e-4, "TSLA": 4e-4, "XOM": 1.5e-4,
            "IWM": 1.4e-4, "QQQ": 1.3e-4, "SPY": 1e-4, "CL": 3e-4,
            "EUR/USD": 5e-5, "GBP/USD": 5e-5, "USD/JPY": 6e-5}  # fmt: skip
OPTION_VOL = {"AAPL": 0.27, "NVDA": 0.45, "TSLA": 0.55, "QQQ": 0.20, "SPY": 0.16}
START_REPO = {"REPO GC O/N": 3.70, "REPO GC 1W": 3.68, "REPO GC 1M": 3.64, "REPO 10Y O/N": 3.35}

# (half spread in ticks, typical size at the best price in lots)
DEPTH = {
    AssetClass.EQUITY: (1, 400),
    AssetClass.OPTION: (3, 100),
    AssetClass.FUTURE: (1, 60),
    AssetClass.YIELD: (1, 100),
    AssetClass.BOND: (1, 5000),
    AssetClass.REPO: (2, 50),
    AssetClass.FX: (4, 2000),
}


class SimulatedMarket:
    def __init__(self, seed: int | None = None):
        self._random = random.Random(seed)
        self._prices = dict(START_PRICES)
        self._yields = dict(START_YIELDS)
        self._repo = dict(START_REPO)
        self._real: set[str] = set()  # prices that are set rather than made up

    @property
    def prices(self) -> Mapping[str, float]:
        return self._prices

    def follow(self, symbol: str, price: float) -> None:
        """Use a real price from now on, so that whatever depends on it agrees."""
        self._prices[symbol] = price
        self._real.add(symbol)

    @property
    def real(self) -> Set[str]:
        return self._real

    def save(self) -> str:
        return json.dumps([self._prices, list(self._yields.items()), self._repo])

    def restore(self, saved: str) -> None:
        prices, yields, repo = json.loads(saved)
        self._prices |= prices
        self._yields |= {tenor: level for tenor, level in yields}
        self._repo |= repo

    def tick(self, instruments: Iterable[Instrument]) -> list[Quote]:
        gauss = self._random.gauss
        market = gauss(0, 1)
        for symbol, vol in STEP_VOL.items():
            if symbol in self._real:
                continue
            shared = market if symbol in STOCKS else gauss(0, 1)
            self._prices[symbol] *= math.exp(vol * (0.7 * shared + 0.7 * gauss(0, 1)))
        parallel = gauss(0, 0.0012)
        for tenor in self._yields:
            self._yields[tenor] += parallel + gauss(0, 0.0004)
        for symbol in self._repo:
            self._repo[symbol] += gauss(0, 0.0008)
        settle = dates.add_settlement_days(dates.trade_date(), 1)
        return [self._quote(i, self._fair_value(i, settle)) for i in instruments]

    def _fair_value(self, i: Instrument, settle: date) -> float:
        match i.asset_class:
            case AssetClass.EQUITY | AssetClass.FX:
                return self._prices[i.symbol]
            case AssetClass.OPTION:
                return pricing.option_value(
                    i.right, self._prices[i.underlying], float(i.strike),
                    years_to(i.expiry), RISK_FREE_RATE, OPTION_VOL[i.underlying],
                ).price  # fmt: skip
            case AssetClass.BOND if settle >= i.maturity:
                return 100
            case AssetClass.BOND:
                return pricing.bond_price(
                    float(i.coupon), i.maturity, settle, self._yields[i.tenor_years]
                )
            case AssetClass.YIELD:
                return self._yields[10] + 0.1 * years_to(i.expiry)
            case AssetClass.REPO:
                return self._repo[i.symbol.rsplit(maxsplit=1)[0]]
            case AssetClass.FUTURE:
                # Later contracts differ by what it costs, or earns, to wait for them.
                years = years_to(i.expiry)
                if i.symbol.startswith("ES"):
                    return self._prices["SPY"] * 10 * (1 + 0.03 * years)
                if i.symbol.startswith("ZN"):
                    moved_bp = (self._yields[10] - START_YIELDS[10]) * 100
                    return 112 - years - moved_bp * float(i.fixed_dv01 / i.multiplier)
                return self._prices["CL"] * (1 + 0.04 * years)
        raise ValueError(f"No price model for {i.symbol}")

    def _quote(self, i: Instrument, fair: float) -> Quote:
        half_spread, depth = DEPTH[i.asset_class]
        ticks = Decimal(fair) / i.tick
        bid = (ticks.to_integral_value(ROUND_FLOOR) - (half_spread - 1)) * i.tick
        ask = (ticks.to_integral_value(ROUND_CEILING) + (half_spread - 1)) * i.tick
        bid = max(bid, i.tick)
        ask = max(ask, bid + i.tick)
        size = lambda: max(1, round(depth * self._random.uniform(0.3, 1.7))) * i.lot  # noqa: E731
        return Quote(i.symbol, bid, ask, size(), size())
