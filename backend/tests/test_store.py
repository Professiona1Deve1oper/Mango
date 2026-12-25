import sqlite3
from decimal import Decimal as D

import pytest

from ems.app import Simulation
from ems.domain import OrderRequest
from ems.store import Store
from tests.conftest import Desk


@pytest.fixture
def path(tmp_path):
    return tmp_path / "ems.db"


def restart(desk, path):
    desk.engine.store.close()
    return Desk(Store(path))


def test_everything_survives_a_restart(path):
    desk = Desk(Store(path))
    desk.quote("AAPL", 99, 100, size=60)
    desk.send("BUY", 50, "AAPL")
    working = desk.send("BUY", 100, "AAPL", "LIMIT", limit_price=100, client_order_id="w")
    assert working.filled_quantity == 10
    desk.send("BUY", 99999, "AAPL")  # rejected
    before = desk.engine

    after = restart(desk, path)
    assert after.engine.orders == before.orders
    assert after.engine.fills == before.fills
    assert after.engine.positions == before.positions

    after.quote("AAPL", 99, 100)
    after.engine.resume()
    after.quote("AAPL", 97, 98)
    order = after.engine.orders[working.id]
    assert (order.status, order.filled_quantity) == ("FILLED", 100)
    # Same request again: still recognised, and new ids do not collide.
    assert after.send("BUY", 100, "AAPL", "LIMIT", limit_price=100, client_order_id="w") is order
    assert after.send("BUY", 1, "AAPL", client_order_id="n").id not in before.orders


def test_triggered_stop_and_unanswered_cancel_resume_correctly(path):
    desk = Desk(Store(path))
    desk.quote("AAPL", 100, 101, size=10)
    stop = desk.send("SELL", 30, "AAPL", "STOP", stop_price=95)
    desk.quote("AAPL", 94, 95, size=10)
    desk.venues["EQUITY"].cancel = lambda order: None
    waiting = desk.send("BUY", 5, "AAPL", "LIMIT", limit_price=90)
    desk.engine.cancel(waiting.id)

    after = restart(desk, path)
    after.quote("AAPL", 99, 100)  # back above the stop
    after.engine.resume()
    after.quote("AAPL", 99, 100)
    assert after.engine.orders[stop.id].status == "FILLED"
    assert after.engine.orders[waiting.id].status == "CANCELED"


def test_kill_switch_survives_a_restart(path):
    desk = Desk(Store(path))
    desk.engine.set_kill_switch(True)
    assert restart(desk, path).engine.kill_switch


def test_simulated_prices_continue_after_a_restart(path):
    first = Simulation(seed=1, store=Store(path))
    first.engine.submit(
        OrderRequest(client_order_id="a", symbol="AAPL", side="BUY", type="MARKET", quantity=10)
    )
    for _ in range(500):
        first.tick()
    first.save_market()
    mid = first.engine.quotes["AAPL"].mid
    first.store.close()
    second = Simulation(seed=2, store=Store(path))
    assert abs(second.engine.quotes["AAPL"].mid / mid - 1) < D("0.002")
    assert second.engine.positions["AAPL"].quantity == 10


def test_two_servers_cannot_share_a_database(path):
    first = Store(path)
    with pytest.raises(sqlite3.OperationalError):
        Store(path)
    first.close()
    Store(path)


def test_a_failed_write_saves_nothing(path):
    desk = Desk(Store(path))
    desk.quote("AAPL", 99, 100)
    order = desk.send("BUY", 1, "AAPL")
    request = desk.engine._requests[order.client_order_id][0]
    order.reason = "changed"
    with pytest.raises(KeyError):
        desk.engine.store.write(orders=[(order, request)], ledger=["not a ledger entry"])
    assert desk.engine.store.orders()[0][0].reason is None
