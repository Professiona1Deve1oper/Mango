from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D

import pytest
from pydantic import ValidationError

from ems import engine
from ems.algos import AlgoManager, AlgoRefused, AlgoRequest
from ems.domain import AssetClass, ExitLevels, OrderRequest, now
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


def enter(desk, algos, side="BUY", quantity=100, id="n", type="MARKET", limit=None, **levels):
    return algos.enter(OrderRequest(
        client_order_id=id, symbol="AAPL", side=side, type=type, quantity=quantity,
        limit_price=limit, exit=levels,
    ))  # fmt: skip


@pytest.fixture
def flat(desk):
    desk.quote("AAPL", 100, 100)
    return AlgoManager(desk.engine)


def exits(algos):
    return [v for v in algos.views() if v.algo.request.strategy == "EXIT"]


def test_attached_exit_starts_with_the_fill(desk, flat):
    enter(desk, flat, take_profit=110, stop_loss=90)
    (view,) = exits(flat)
    assert (view.algo.status, view.quantity, view.stop_price) == ("RUNNING", 100, 90)
    assert [o.limit_price for o in desk.engine.open_orders()] == [110]
    move(desk, flat, 89)
    assert (held(desk), view.algo.status) == (0, "COMPLETED")


def test_attached_exit_waits_for_a_limit_and_follows_partial_fills(desk, flat):
    order = enter(desk, flat, type="LIMIT", limit=95, take_profit=110, stop_loss=90)
    move(desk, flat, 85 + 11)
    assert not exits(flat)
    move(desk, flat, 95, size=30)
    assert exits(flat)[0].stop_price == 90
    move(desk, flat, 95, size=30)
    flat.tick()
    target = next(o for o in desk.engine.open_orders() if o.id != order.id)
    assert (target.quantity, order.filled_quantity) == (60, 60)
    # The stop closes what filled, and the rest of the order goes away.
    move(desk, flat, 90, size=20)
    assert order.status == "CANCELED" and "closing the position" in order.reason
    move(desk, flat, 90)
    assert (held(desk), exits(flat)[0].algo.status) == (0, "COMPLETED")
    assert not desk.engine.open_orders()


def test_attached_exit_on_a_short(desk, flat):
    enter(desk, flat, side="SELL", take_profit=90, trail_by=5)
    move(desk, flat, 95)
    move(desk, flat, 100)
    assert held(desk) == 0


def test_attached_exit_goes_when_the_order_does(desk, flat):
    order = enter(desk, flat, type="LIMIT", limit=95, stop_loss=90)
    desk.engine.cancel(order.id)
    flat.tick()
    assert not exits(flat)
    enter(desk, flat, id="again", stop_loss=90)  # nothing is in the way
    assert len(exits(flat)) == 1


@pytest.mark.parametrize(
    ("levels", "why"),
    [({"take_profit": 99}, "above"), ({"stop_loss": 101}, "below"), ({"stop_loss": "90.001"}, "mult")],
)
def test_attached_levels_must_make_sense(desk, flat, levels, why):
    with pytest.raises(AlgoRefused, match=why):
        enter(desk, flat, **levels)
    assert not desk.engine.orders


def test_one_exit_at_a_time(desk, flat):
    enter(desk, flat, type="LIMIT", limit=95, stop_loss=90)
    with pytest.raises(AlgoRefused, match="already has"):
        enter(desk, flat, id="other", stop_loss=90)


def test_resending_an_order_does_not_add_an_exit(desk, flat):
    first = enter(desk, flat, stop_loss=90)
    assert enter(desk, flat, stop_loss=90) is first
    assert (held(desk), len(exits(flat))) == (100, 1)


def test_attached_exit_survives_a_restart():
    store = Store()
    desk = Desk(store)
    desk.quote("AAPL", 100, 100)
    enter(desk, AlgoManager(desk.engine), type="LIMIT", limit=95, stop_loss=90)
    again = Desk(store)
    again.quote("AAPL", 96, 96)
    again.engine.resume()
    algos = AlgoManager(again.engine)
    algos.stop_interrupted()
    move(again, algos, 95)
    move(again, algos, 94)
    assert held(again) == 100
    once_more = Desk(store)
    once_more.quote("AAPL", 94, 94)
    once_more.engine.resume()
    algos = AlgoManager(once_more.engine)
    move(once_more, algos, 89)
    assert (held(once_more), len(exits(algos))) == (0, 1)


def test_close_all(desk, flat):
    desk.quote("AAPL", 100, 100)
    desk.quote("EUR/USD", "1.08", "1.0801")
    repo = desk.symbol("REPO GC O/N")
    desk.quote(repo, "3.70", "3.70")
    desk.send("SELL", 100_000, "EUR/USD")
    desk.send("BUY", 1_000_000, repo)
    enter(desk, flat, take_profit=110)
    waiting = desk.send("BUY", 10, "AAPL", "LIMIT", limit_price=90)
    assert flat.close_all() == [repo]
    flat.tick()
    assert (held(desk), desk.position("EUR/USD").quantity) == (0, 0)
    assert waiting.reason == "All positions are being closed"
    assert not desk.engine.open_orders()
    assert not [v for v in flat.views() if v.algo.status == "RUNNING"]


def test_close_all_splits_what_is_over_the_order_limit(desk, flat):
    for n in range(3):
        desk.send("BUY", 9_000, "AAPL")
    flat.close_all()
    for _ in range(5):
        flat.tick()
    assert held(desk) == 0
    assert max(o.quantity for o in desk.engine.orders.values() if o.side == "SELL") < 10_000


def test_close_all_needs_trading_to_be_on(desk, flat):
    desk.send("BUY", 10, "AAPL")
    desk.engine.set_kill_switch(True)
    with pytest.raises(AlgoRefused, match="Resume"):
        flat.close_all()


def test_retries_slow_down_when_nothing_fills(desk, flat, monkeypatch):
    desk.send("BUY", 100, "AAPL")
    desk.quote("AAPL", 100, 100, size=0)
    flat.close_all()
    start = now()
    for second in range(600):
        monkeypatch.setattr(engine, "now", lambda at=start + timedelta(seconds=second): at)
        desk.quote("AAPL", 100, 100, size=0)
        flat.tick(start + timedelta(seconds=second))
    assert 3 < len(desk.engine.orders) < 20
    desk.quote("AAPL", 100, 100)
    flat.tick(start + timedelta(seconds=700))
    assert held(desk) == 0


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


def test_changing_a_target_moves_the_order_at_the_venue(desk, algos):
    exit = protect(algos, take_profit=110, stop_loss=90)
    algos.change_exit(exit.id, ExitLevels(take_profit=105, stop_loss=95))
    [order] = desk.engine.open_orders()
    assert (order.limit_price, exit.status) == (105, "RUNNING")
    move(desk, algos, 95)
    assert held(desk) == 0 and exit.status == "COMPLETED"


def test_a_target_can_be_dropped_or_added(desk, algos):
    exit = protect(algos, take_profit=110)
    algos.change_exit(exit.id, ExitLevels(stop_loss=95))
    assert not desk.engine.open_orders()
    algos.change_exit(exit.id, ExitLevels(take_profit=101))
    move(desk, algos, 101)
    assert held(desk) == 0


def test_a_new_trailing_distance_counts_from_the_price_now(desk, algos):
    exit = protect(algos, trail_by=5)
    move(desk, algos, 120)
    move(desk, algos, 117)
    algos.change_exit(exit.id, ExitLevels(trail_by=5, take_profit=130))
    assert exit.stop_price == 115  # the distance is the same, so nothing else changes
    algos.change_exit(exit.id, ExitLevels(trail_by=2))
    assert exit.stop_price == 115
    move(desk, algos, 118)
    assert exit.stop_price == 116 and held(desk) == 100


def test_a_change_survives_a_restart(tmp_path):
    store = Store(tmp_path / "x.db")
    desk = Desk(store)
    desk.quote("AAPL", 100, 100)
    desk.send("BUY", 100, "AAPL")
    algos = AlgoManager(desk.engine)
    algos.change_exit(protect(algos, stop_loss=90).id, ExitLevels(stop_loss=97))
    again = Desk(store)
    move(again, AlgoManager(again.engine), 96)
    assert held(again) == 0


def test_changes_that_are_refused(desk, algos):
    exit = protect(algos, take_profit=110, stop_loss=90)
    for levels, why in (
        ({"stop_loss": 100}, "at once"), ({"take_profit": 99}, "already reached"), ({"stop_loss": "90.001"}, "mult"),
    ):  # fmt: skip
        with pytest.raises(AlgoRefused, match=why):
            algos.change_exit(exit.id, ExitLevels(**levels))
    assert (exit.request.take_profit, exit.request.stop_loss) == (110, 90)
    [order] = desk.engine.open_orders()
    assert order.limit_price == 110
    algos.cancel(exit.id)
    with pytest.raises(AlgoRefused, match="too late"):
        algos.change_exit(exit.id, ExitLevels(stop_loss=95))
