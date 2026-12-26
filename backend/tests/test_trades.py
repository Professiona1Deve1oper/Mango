from decimal import Decimal as D

import pytest

from ems import trades
from ems.domain import AssetClass
from ems.store import Store
from tests.conftest import Desk


def closed(desk):
    return desk.engine.closed_trades()


def at(desk, price, symbol="AAPL"):
    desk.quote(symbol, price, price)


def test_a_trade_runs_from_flat_to_flat(desk):
    at(desk, 100)
    desk.send("BUY", 100, "AAPL")
    at(desk, 90)
    desk.send("BUY", 100, "AAPL")
    at(desk, 110)
    desk.send("SELL", 50, "AAPL")
    assert closed(desk) == []
    desk.send("SELL", 150, "AAPL")
    (trade,) = closed(desk)
    assert (trade.quantity, trade.pnl) == (200, 3000)
    assert trade.opened_at < trade.closed_at


def test_going_straight_from_long_to_short_ends_a_trade(desk):
    at(desk, 100)
    desk.send("BUY", 100, "AAPL")
    at(desk, 101)
    desk.send("SELL", 300, "AAPL")
    at(desk, 103)
    desk.send("BUY", 200, "AAPL")
    assert [(t.quantity, t.pnl) for t in closed(desk)] == [(100, 100), (-200, -400)]


def test_results_are_in_dollars(desk):
    at(desk, 100, "USD/JPY")
    desk.send("BUY", 1000, "USD/JPY")
    at(desk, 125, "USD/JPY")
    desk.send("SELL", 1000, "USD/JPY")
    assert closed(desk)[0].pnl == 200  # 25,000 yen at 125


def test_stats(desk):
    assert trades.stats([]).trades == 0
    for enter, leave in ((100, 103), (100, 101), (100, 98), (100, 100)):
        at(desk, enter)
        desk.send("BUY", 100, "AAPL")
        at(desk, leave)
        desk.send("SELL", 100, "AAPL")
    s = trades.stats(closed(desk))
    assert (s.trades, s.winners, s.losers) == (4, 2, 1)
    assert (s.average_win, s.average_loss, s.profit_factor) == (200, -200, 2)
    assert (s.best, s.worst) == (300, -200)


def test_notes_follow_the_trade():
    store = Store()
    desk = Desk(store)
    at(desk, 100)
    first = desk.send("BUY", 100, "AAPL")
    flip = desk.send("SELL", 200, "AAPL")
    last = desk.send("BUY", 100, "AAPL")
    unrelated = desk.send("BUY", 100, "AAPL")
    for order, note in ((first, "Cheap after earnings."), (flip, "Changed my mind"), (unrelated, "x")):
        desk.engine.set_note(order.id, note)
    expected = ["Cheap after earnings. Changed my mind", "Changed my mind"]
    assert [t.note for t in closed(desk)] == expected
    again = Desk(store)
    at(again, 100)
    assert [t.note for t in closed(again)] == expected
    again.engine.set_note(last.id, "Took the loss")
    assert closed(again)[1].note == "Changed my mind. Took the loss"


def test_trades_come_back_after_a_restart():
    store = Store()
    desk = Desk(store)
    at(desk, 100)
    desk.send("BUY", 100, "AAPL")
    desk.send("SELL", 60, "AAPL")
    at(desk, 105)
    desk.send("SELL", 40, "AAPL")
    again = Desk(store)
    at(again, 105)
    assert closed(again) == closed(desk) != []


@pytest.mark.parametrize("asset", [AssetClass.BOND, AssetClass.REPO, AssetClass.OPTION])
def test_trades_add_up_to_the_result(desk, asset):
    symbol = desk.find(asset)
    at(desk, 100, "AAPL")
    at(desk, "3.5", symbol)
    lot = desk.instruments[symbol].lot
    desk.send("BUY", lot * 10, symbol)
    at(desk, "3.75", symbol)
    desk.send("SELL", lot * 10, symbol)
    view = desk.position(symbol)
    assert closed(desk)[0].pnl == view.realized + view.carry - view.commission != 0
