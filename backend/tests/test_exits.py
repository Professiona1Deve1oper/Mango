from dataclasses import replace
from decimal import Decimal as D

import pytest
from pydantic import ValidationError

from ems.algos import AlgoManager, AlgoRefused, AlgoRequest
from ems.domain import AssetClass
from ems.store import Store
from tests.conftest import Desk


@pytest.fixture
def algos(desk):
    desk.quote("AAPL", 100, 100)
    desk.send("BUY", 100, "AAPL")
    return AlgoManager(desk.engine)


def protect(algos, quantity=100, side="SELL", id="e", **levels):
    return algos.start(
        AlgoRequest(client_order_id=id, strategy="EXIT", symbol="AAPL", side=side,
                    quantity=quantity, **levels)
    )  # fmt: skip


def move(desk, algos, price, size=1_000_000):
    desk.quote("AAPL", price, price, size=size)
    algos.tick()


def held(desk):
    return desk.position("AAPL").quantity


def test_target_fills_and_the_stop_goes_away(desk, algos):
    algo = protect(algos, take_profit=110, stop_loss=90)
    move(desk, algos, 111)
    assert (algo.status, held(desk)) == ("COMPLETED", 0)
    move(desk, algos, 80)
    assert held(desk) == 0


def test_stop_cancels_the_target_and_closes(desk, algos):
    algo = protect(algos, take_profit=110, stop_loss=90)
    move(desk, algos, 90, size=60)  # not enough size for all of it
    assert (algo.triggered, held(desk)) == (True, 40)
    move(desk, algos, 95)  # once triggered it finishes, even if the price recovers
    assert (algo.status, held(desk)) == ("COMPLETED", 0)
    assert not desk.engine.open_orders()


def test_trailing_stop_follows_up_but_not_down(desk, algos):
    algo = protect(algos, trail_by=5)
    move(desk, algos, 120)
    move(desk, algos, 116)
    assert (algo.stop_price, held(desk)) == (115, 100)
    move(desk, algos, 114)
    assert held(desk) == 0


def test_short_position(desk, algos):
    desk.send("SELL", 300, "AAPL")
    algo = protect(algos, quantity=200, side="BUY", trail_by=5)
    move(desk, algos, 80)
    assert algo.stop_price == 85
    move(desk, algos, 86)
    assert held(desk) == 0


def test_never_opens_a_new_position(desk, algos):
    algo = protect(algos, take_profit=110, stop_loss=90)
    desk.send("SELL", 70, "AAPL")  # partly closed by hand
    algos.tick()
    (target,) = desk.engine.open_orders()
    assert target.quantity == 30
    desk.send("SELL", 30, "AAPL")
    algos.tick()
    assert (algo.status, algo.reason) == ("COMPLETED", "The position was already closed")
    assert not desk.engine.open_orders()


def test_large_position_is_closed_in_allowed_sizes(desk, algos):
    limits = desk.engine.limits
    equity = replace(limits.by_asset[AssetClass.EQUITY], max_order_usd=D(4_000))
    desk.engine.limits = replace(limits, by_asset={**limits.by_asset, AssetClass.EQUITY: equity})
    algo = protect(algos, stop_loss=90)
    for _ in range(4):
        move(desk, algos, 90)
    assert (algo.status, held(desk)) == ("COMPLETED", 0)
    assert all(o.status != "REJECTED" for o in desk.engine.orders.values())


def test_refusals(desk, algos):
    for levels, message in (
        ({"stop_loss": 101}, "trigger at once"),
        ({"take_profit": 99}, "already reached"),
        ({"quantity": 101, "stop_loss": 90}, "more than the position"),
        ({"side": "BUY", "stop_loss": 110}, "more than the position"),
        ({"take_profit": "110.001"}, "multiple of"),
    ):
        with pytest.raises(AlgoRefused, match=message):
            protect(algos, id=message, **levels)
    protect(algos, stop_loss=90)
    with pytest.raises(AlgoRefused, match="already has an exit"):
        protect(algos, id="second", stop_loss=80)
    with pytest.raises(ValidationError):
        protect(algos, id="none")


def test_protection_survives_a_restart(tmp_path):
    desk = Desk(Store(tmp_path / "x.db"))
    desk.quote("AAPL", 100, 100)
    desk.send("BUY", 100, "AAPL")
    algos = AlgoManager(desk.engine)
    protect(algos, trail_by=5, take_profit=130)
    move(desk, algos, 120)
    desk.engine.store.close()

    after = Desk(Store(tmp_path / "x.db"))
    after.quote("AAPL", 118, 118)
    algos = AlgoManager(after.engine)
    after.engine.resume()
    algos.stop_interrupted()
    move(after, algos, 114)
    assert held(after) == 0
    assert not after.engine.open_orders()
