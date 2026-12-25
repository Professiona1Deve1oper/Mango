import itertools
from decimal import Decimal

import pytest

from ems.dates import trade_date
from ems.domain import AssetClass, OrderRequest, Quote
from ems.engine import Engine
from ems.instruments import build_catalog
from ems.venues.simulated import SimulatedVenue


class Desk:
    """An engine and simulated venues, with quotes set by hand."""

    def __init__(self, commission=0):
        self.instruments = build_catalog(trade_date())
        self.venues = {
            a: SimulatedVenue(f"SIM-{a}", lambda q: q * Decimal(str(commission)))
            for a in AssetClass
        }
        self.engine = Engine(self.instruments, self.venues)
        self._ids = itertools.count(1)

    def quote(self, symbol, bid, ask, size=1_000_000_000):
        q = Quote(symbol, Decimal(str(bid)), Decimal(str(ask)), Decimal(size), Decimal(size))
        self.engine.on_quotes([q])
        self.venues[self.instruments[symbol].asset_class].on_quote(q)

    def send(self, side, quantity, symbol, type="MARKET", **extra):
        extra.setdefault("client_order_id", f"c{next(self._ids)}")
        return self.engine.submit(
            OrderRequest(symbol=symbol, side=side, type=type, quantity=quantity, **extra)
        )

    def position(self, symbol):
        return next(v for v in self.engine.position_views() if v.symbol == symbol)

    def find(self, asset_class, prefix=""):
        return next(
            s for s, i in self.instruments.items()
            if i.asset_class == asset_class and s.startswith(prefix)
        )


@pytest.fixture
def desk():
    return Desk()
