"""Once a day's loss reaches its limit, only closing is allowed."""

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from ems import dates
from ems.algos import AlgoRequest
from ems.app import Simulation
from ems.domain import AmendRequest, ExitLevels, OrderRequest
from ems.engine import AmendRefused
from ems.store import Store


class Trader:
    def __init__(self, store=None):
        self.sim = Simulation(seed=1, store=store)
        self.engine, self.algos, self.n = self.sim.engine, self.sim.algos, 0

    def order(self, side, quantity, type="MARKET", symbol="AAPL", **extra):
        self.n += 1
        return OrderRequest(client_order_id=f"{id(self)}-{self.n}", symbol=symbol, side=side,
                            type=type, quantity=quantity, **extra)  # fmt: skip

    def send(self, *args, **extra):
        return self.algos.enter(self.order(*args, **extra))

    def lose(self, dollars=1):
        """Set the limit so that the loss so far (the spread paid) passes it."""
        self.engine.set_limits(replace(self.engine.limits, max_daily_loss_usd=D(dollars)))
        self.sim.check_loss()


@pytest.fixture
def trader(monkeypatch):
    monkeypatch.setattr(dates, "trade_date", lambda: date(2026, 12, 14))
    return Trader()


def test_only_closing_is_allowed(trader):
    trader.send("BUY", 100)
    trader.send("SELL", 100, symbol="MSFT")
    trader.lose()
    assert trader.engine.loss_stopped
    assert "loss reached" in trader.send("BUY", 1).reason
    assert "loss reached" in trader.send("SELL", 1, symbol="MSFT").reason
    assert "loss reached" in trader.send("SELL", 101).reason  # it would end up short
    assert "loss reached" in trader.send("BUY", 1, symbol="SPY").reason
    assert trader.send("SELL", 100).status == "FILLED"
    assert trader.send("BUY", 100, symbol="MSFT").status == "FILLED"


def test_working_orders_that_open_are_cancelled(trader):
    trader.send("BUY", 100)
    opening = trader.send("BUY", 10, "LIMIT", limit_price=220)
    flipping = trader.send("SELL", 150, "LIMIT", limit_price=240)
    closing = trader.send("SELL", 100, "LIMIT", limit_price=241)
    trader.lose()
    assert [o.status for o in (opening, flipping, closing)] == ["CANCELED", "CANCELED", "WORKING"]
    assert opening.reason == "Today's loss reached its limit"
    with pytest.raises(AmendRefused, match="loss reached"):
        trader.engine.amend(closing.id, AmendRequest(quantity=101))


def test_exits_carry_on_and_other_algorithms_stop(trader):
    trader.send("BUY", 100, exit=ExitLevels(stop_loss=D(100)))
    twap = trader.algos.start(
        AlgoRequest(client_order_id="t", symbol="AAPL", side="BUY", quantity=1000,
                    strategy="TWAP", slices=10, minutes=10)
    )  # fmt: skip
    trader.lose()
    assert {a.algo.request.strategy: a.algo.status for a in trader.algos.views()} == {
        "EXIT": "RUNNING", "TWAP": "STOPPED",
    }  # fmt: skip
    assert twap.reason == "Today's loss reached its limit"


def test_raising_the_limit_lifts_it(trader):
    trader.send("BUY", 100)
    trader.lose()
    trader.lose(1000)
    assert not trader.engine.loss_stopped
    assert trader.send("BUY", 1).status == "FILLED"


def test_other_limits_do_not_lift_it(trader):
    trader.send("BUY", 100)
    trader.lose()
    trader.engine.set_limits(replace(trader.engine.limits, max_gross_usd=D(10**9)))
    assert trader.engine.loss_stopped


def test_it_lasts_over_a_restart_but_not_into_the_next_day(monkeypatch):
    today = date(2026, 12, 14)
    monkeypatch.setattr(dates, "trade_date", lambda: today)
    store = Store()
    first = Trader(store)
    first.send("BUY", 100)
    first.lose()
    first.sim.save_market()
    again = Trader(store)
    assert again.engine.loss_stopped
    today += timedelta(1)
    again.engine.set_limits(replace(again.engine.limits, max_daily_loss_usd=D(400_000)))
    again.engine.stop_for_loss()
    again.sim.tick()
    assert not again.engine.loss_stopped
    assert again.send("BUY", 1).status == "FILLED"
