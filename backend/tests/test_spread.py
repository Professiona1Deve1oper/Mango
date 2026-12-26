"""Several orders that fill all at once, or are not sent."""

from datetime import date
from decimal import Decimal as D

import pytest

from ems import dates
from ems.domain import OrderRequest
from ems.engine import STARTING_CASH, DuplicateOrder, SpreadRefused
from ems.store import Store
from tests.conftest import Desk

LOW, HIGH, PUT = (f"AAPL 270115 {name}" for name in ("230C", "235C", "230P"))


@pytest.fixture(autouse=True)
def monday(monkeypatch):
    monkeypatch.setattr(dates, "trade_date", lambda: date(2026, 12, 14))


def quoted(store=None):
    desk = Desk(store)
    desk.quote("AAPL", 230, 230)
    desk.quote(LOW, 7, 7, size=50)
    desk.quote(HIGH, 4, 4, size=20)
    desk.quote(PUT, 7, 7, size=50)
    return desk


@pytest.fixture
def desk():
    return quoted()


def request(side, symbol, quantity=1, **changes):
    return OrderRequest(**{"client_order_id": f"{side} {symbol}", "side": side, "symbol": symbol,
                           "type": "MARKET", "quantity": quantity, **changes})  # fmt: skip


def held(desk):
    return {s: p.quantity for s, p in desk.engine.positions.items() if p.quantity}


def refused(desk, *requests, because):
    with pytest.raises(SpreadRefused, match=because):
        desk.engine.submit_together(list(requests))
    assert not desk.engine.orders and not held(desk)


def test_both_sides_fill(desk):
    orders = desk.engine.submit_together([request("SELL", HIGH, 20), request("BUY", LOW, 20)])
    assert [(o.symbol, o.status) for o in orders] == [(LOW, "FILLED"), (HIGH, "FILLED")]
    assert held(desk) == {LOW: 20, HIGH: -20}
    # Trying again after a lost answer does not trade again.
    again = desk.engine.submit_together([request("SELL", HIGH, 20), request("BUY", LOW, 20)])
    assert {o.id for o in again} == {o.id for o in orders} and len(desk.engine.fills) == 2
    with pytest.raises(DuplicateOrder):
        desk.engine.submit_together([request("SELL", HIGH, 20), request("BUY", PUT, 20)])


def test_nothing_is_sent_if_one_side_is_too_large(desk):
    refused(desk, request("BUY", LOW, 21), request("SELL", HIGH, 21), because="Only 20 can fill")


def test_other_reasons_to_refuse(desk):
    good = request("BUY", LOW)
    refused(desk, good, request("SELL", LOW), because="different instrument")
    refused(desk, good, request("SELL", "NOPE"), because="Unknown symbol")
    refused(desk, good, request("SELL", HIGH, "0.5"), because="multiple")
    refused(desk, good, request("SELL", HIGH, type="LIMIT", limit_price=4), because="market orders")
    refused(desk, good, request("SELL", "AAPL 270115 240C"), because="no price")
    desk.engine.set_kill_switch(True)
    refused(desk, good, request("SELL", HIGH), because="Kill switch")


def test_margin_is_for_the_pair(desk):
    """Enough money for the spread, but not for the sold side alone."""
    desk.engine.transfer(D(5_000) - STARTING_CASH)
    assert "margin" in desk.engine.why_not(request("SELL", HIGH, 5))
    desk.engine.submit_together([request("SELL", HIGH, 5), request("BUY", LOW, 5)])
    assert held(desk) == {LOW: 5, HIGH: -5}
    assert not desk.engine.funds().margin_call

    # Closing it again is allowed too, whichever side comes first.
    desk.engine.submit_together(
        [request("SELL", LOW, 5), request("BUY", HIGH, 5)]
    )
    assert not held(desk)


def test_too_little_money_for_the_pair(desk):
    desk.engine.transfer(D(5_000) - STARTING_CASH)
    refused(desk, request("SELL", HIGH, 5), request("SELL", PUT, 5), because="of margin")


def test_no_opening_after_the_loss_limit(desk):
    desk.engine.stop_for_loss()
    refused(desk, request("BUY", LOW), request("SELL", HIGH), because="loss reached")


def test_both_sides_are_saved():
    store = Store()
    quoted(store).engine.submit_together([request("BUY", LOW, 2), request("SELL", HIGH, 2)])
    assert held(Desk(store)) == {LOW: 2, HIGH: -2}


def test_sent_one_by_one_where_a_venue_cannot_fill_them_together(desk, monkeypatch):
    for venue in desk.venues.values():
        monkeypatch.setattr(venue, "fills_at_once", False)
    refused(desk, request("BUY", LOW), request("SELL", HIGH, "0.5"), because="multiple")
    orders = desk.engine.submit_together([request("BUY", LOW, 60), request("SELL", HIGH, 60)])
    assert [o.filled_quantity for o in orders] == [50, 20]


def test_a_butterfly_sells_two_for_each_it_buys(desk):
    top = "AAPL 270115 240C"
    desk.quote(top, 2, 2, size=50)
    refused(desk, request("BUY", LOW, 11), request("SELL", HIGH, 22), request("BUY", top, 11),
            because="Only 10 can fill")  # fmt: skip
    desk.engine.transfer(D(5_000) - STARTING_CASH)
    desk.engine.submit_together(
        [request("BUY", LOW, 5), request("SELL", HIGH, 10), request("BUY", top, 5)]
    )
    assert held(desk) == {LOW: 5, HIGH: -10, top: 5}
    # Both sold ones are covered, so it needs no more than what the bought ones cost.
    assert desk.engine.funds().initial == 5 * (7 + 2) * 100
