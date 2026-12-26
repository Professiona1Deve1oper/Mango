from datetime import date
from decimal import Decimal as D

import pytest
from pydantic import ValidationError

from ems import dates
from ems.algos import AlgoManager, AlgoRefused, AlgoRequest
from ems.instruments import build_catalog
from ems.risk import RiskLimits
from ems.store import Store
from tests.conftest import Desk


def wait(when="SPY", price=610, **changes):
    return AlgoRequest(**{"client_order_id": "w", "strategy": "WAIT", "symbol": "AAPL", "side": "BUY",
                          "quantity": 100, "when_symbol": when, "when_price": price, **changes})  # fmt: skip


def prices(desk, aapl=100, spy=600):
    desk.quote("AAPL", aapl, aapl)
    desk.quote("SPY", spy, spy)


@pytest.fixture
def algos(desk):
    prices(desk)
    return AlgoManager(desk.engine)


def test_sends_once_when_another_instrument_rises_to_a_price(desk, algos):
    algo = algos.start(wait())
    for spy in (609, 605):
        prices(desk, spy=spy)
        algos.tick()
    assert not desk.engine.orders and algo.status == "RUNNING"
    prices(desk, aapl=103, spy=611)
    algos.tick()
    algos.tick()
    [order] = desk.engine.orders.values()
    assert (order.filled_quantity, order.average_price, algo.status) == (100, 103, "COMPLETED")
    assert algos.views()[0].cost_usd == 0  # measured from when it was sent


def test_waits_for_a_fall_and_then_rests_at_its_limit(desk, algos):
    algo = algos.start(wait("AAPL", 95, limit_price=94))
    prices(desk, aapl=96)
    algos.tick()
    prices(desk, aapl=95)
    algos.tick()
    [order] = desk.engine.orders.values()
    assert (order.status, order.limit_price, algo.status) == ("WORKING", 94, "RUNNING")
    prices(desk, aapl=94)
    algos.tick()
    assert algo.status == "COMPLETED"


def test_cancelling_the_order_it_sent_ends_it(desk, algos):
    algo = algos.start(wait("AAPL", 95, limit_price=90))
    prices(desk, aapl=95)
    algos.tick()
    desk.engine.cancel(next(iter(desk.engine.orders)))
    algos.tick()
    assert algo.status == "STOPPED" and len(desk.engine.orders) == 1


def test_a_limit_far_from_todays_price_is_fine(desk, algos):
    assert algos.start(wait("AAPL", 150, limit_price=151)).status == "RUNNING"


def test_refused_at_once(desk, algos):
    for request, reason in (
        (wait("NOPE"), "no price for NOPE"),
        (wait(price=600), "already there"),
        (wait(limit_price="100.001"), "multiple of"),
        (wait(quantity="0.5"), "multiple of"),
        (wait(symbol="NOPE"), "."),
    ):
        with pytest.raises(AlgoRefused, match=reason):
            algos.start(request)
    with pytest.raises(ValidationError):
        wait(when=None)


def test_checked_again_when_it_is_sent(desk, algos):
    algo = algos.start(wait())
    desk.engine.set_limits(RiskLimits(max_gross_usd=D(1_000)))
    prices(desk, spy=610)
    algos.tick()
    assert algo.status == "STOPPED" and "rejected" in algo.reason


def test_stopping_trading_ends_it(desk, algos):
    algo = algos.start(wait())
    desk.engine.set_kill_switch(True)
    algos.tick()
    assert algo.status == "STOPPED"


def test_carries_on_after_a_restart():
    store = Store()
    first = Desk(store)
    prices(first)
    AlgoManager(first.engine).start(wait())
    again = Desk(store)
    algos = AlgoManager(again.engine)
    algos.stop_interrupted()
    assert algos.waiting_for() == {"AAPL", "SPY"}
    algos.tick()  # before there are prices
    prices(again, spy=612)
    algos.tick()
    assert algos.views()[0].filled_quantity == 100
    assert algos.waiting_for() == set()


def test_ends_when_what_it_waits_for_has_expired(monkeypatch):
    monkeypatch.setattr(dates, "trade_date", lambda: date(2026, 12, 14))
    desk = Desk()
    prices(desk)
    desk.quote("AAPL 270115 230C", 5, 5)
    algos = AlgoManager(desk.engine)
    algo = algos.start(wait("AAPL 270115 230C", 9))
    monkeypatch.setattr(dates, "trade_date", lambda: date(2027, 1, 19))
    desk.engine.roll(build_catalog(dates.trade_date()))
    algos.tick()
    assert (algo.status, algo.reason) == ("EXPIRED", "AAPL 270115 230C can no longer trade")
