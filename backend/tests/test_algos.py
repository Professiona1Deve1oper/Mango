from datetime import timedelta
from decimal import Decimal as D

import pytest
from pydantic import ValidationError

from ems.algos import AlgoManager, AlgoRefused, AlgoRequest
from ems.domain import AmendRequest
from ems.engine import AmendRefused
from ems.store import Store
from tests.conftest import Desk


@pytest.fixture
def algos(desk):
    desk.quote("AAPL", 99, 100)
    return AlgoManager(desk.engine)


def twap(quantity=100, minutes=10, slices=5, **extra):
    return AlgoRequest(client_order_id="t", strategy="TWAP", symbol="AAPL", side="BUY",
                       quantity=quantity, minutes=minutes, slices=slices, **extra)  # fmt: skip


def iceberg(quantity=100, display=30, limit=100):
    return AlgoRequest(client_order_id="i", strategy="ICEBERG", symbol="AAPL", side="BUY",
                       quantity=quantity, display_quantity=display, limit_price=limit)  # fmt: skip


def filled(algos):
    return algos.views()[0].filled_quantity


def test_twap_keeps_to_its_schedule(desk, algos):
    algo = algos.start(twap())
    done = []
    for minute in range(9):
        algos.tick(algo.created_at + timedelta(minutes=minute))
        done.append(filled(algos))
    assert done == [20, 20, 40, 40, 60, 60, 80, 80, 100]
    assert algo.status == "COMPLETED"
    assert len(desk.engine.orders) == 5


def test_twap_rounds_slices_to_whole_lots(desk, algos):
    algo = algos.start(twap(quantity=10, slices=3))
    for minute in range(10):
        algos.tick(algo.created_at + timedelta(minutes=minute))
    assert [o.quantity for o in desk.engine.orders.values()] == [4, 3, 3]
    assert algo.status == "COMPLETED"


def test_twap_waits_at_its_limit_then_catches_up_or_expires(desk, algos):
    algo = algos.start(twap(limit_price=100))
    desk.quote("AAPL", 104, 105)
    algos.tick(algo.created_at + timedelta(minutes=5))
    assert len(desk.engine.orders) == 1  # does not send orders that cannot trade
    desk.quote("AAPL", 99, 100)
    algos.tick(algo.created_at + timedelta(minutes=6.5))
    assert filled(algos) == 80
    desk.quote("AAPL", 104, 105)
    algos.tick(algo.created_at + timedelta(minutes=10))
    assert (algo.status, algo.reason) == ("EXPIRED", "Time is up with 20 unfilled")


def test_cost_is_measured_from_when_the_algorithm_started(desk, algos):
    algo = algos.start(twap(quantity=100, slices=2))
    desk.quote("AAPL", 101, 102)
    algos.tick(algo.created_at + timedelta(minutes=5))
    # 50 at 100 and 50 at 102, against a starting mid of 99.50.
    assert algos.views()[0].cost_usd == 50 * D("0.5") + 50 * D("2.5")
    # The second order alone arrived at 101.50.
    assert [o.cost_usd for o in desk.engine.orders.values()] == [25, 25]


def test_iceberg_shows_one_piece_at_a_time(desk, algos):
    algo = algos.start(iceberg(limit=95))
    sizes = []
    while algo.status == "RUNNING":
        (working,) = desk.engine.open_orders()
        sizes.append(working.quantity)
        desk.quote("AAPL", 94, 95)
        desk.quote("AAPL", 99, 100)
        algos.tick()
    assert sizes == [30, 30, 30, 10]
    assert (algo.status, algos.views()[0].average_price) == ("COMPLETED", 95)


def test_parent_is_checked_at_full_size(desk, algos):
    with pytest.raises(AlgoRefused, match="over the"):
        algos.start(twap(quantity=50_000, slices=500))
    assert not desk.engine.orders


def test_a_rejected_child_stops_the_algorithm(desk, algos):
    algo = algos.start(twap())
    del desk.engine.quotes["AAPL"]
    algos.tick(algo.created_at + timedelta(minutes=3))
    assert algo.status == "STOPPED"
    assert "No market data" in algo.reason


@pytest.mark.parametrize("how", ["cancel", "child", "kill"])
def test_ways_to_stop(desk, algos, how):
    algo = algos.start(iceberg(limit=95))
    (child,) = desk.engine.open_orders()
    if how == "cancel":
        algos.cancel(algo.id)
    elif how == "child":
        desk.engine.cancel(child.id)
    else:
        desk.engine.set_kill_switch(True)
    algos.tick()
    assert algo.status == ("CANCELED" if how == "cancel" else "STOPPED")
    assert child.status == "CANCELED"
    assert len(desk.engine.orders) == 1


def test_a_child_order_cannot_be_amended(desk, algos):
    algos.start(iceberg(limit=95))
    (child,) = desk.engine.open_orders()
    with pytest.raises(AmendRefused, match="A0001 controls"):
        desk.engine.amend(child.id, AmendRequest(quantity=500))


def test_restart_stops_running_algorithms(tmp_path):
    desk = Desk(Store(tmp_path / "x.db"))
    desk.quote("AAPL", 94, 95, size=10)
    AlgoManager(desk.engine).start(iceberg(limit=95))
    desk.engine.store.close()

    after = Desk(Store(tmp_path / "x.db"))
    after.quote("AAPL", 99, 100)
    algos = AlgoManager(after.engine)
    after.engine.resume()
    algos.stop_interrupted()
    (view,) = algos.views()
    assert (view.algo.status, view.filled_quantity) == ("STOPPED", 10)
    assert not after.engine.open_orders()


def test_parameters_must_match_the_strategy():
    with pytest.raises(ValidationError):
        twap(minutes=None)
    with pytest.raises(ValidationError):
        iceberg(limit=None)
    with pytest.raises(ValidationError):
        iceberg(display=D(200))
