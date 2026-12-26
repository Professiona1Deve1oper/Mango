from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient

from ems import dates
from ems.app import create_app

TODAY, EXPIRY = date(2026, 12, 14), date(2027, 1, 15)
CALL, PUT = "AAPL 270115 230C", "AAPL 270115 230P"


@pytest.fixture
def held(desk, monkeypatch):
    monkeypatch.setattr(dates, "trade_date", lambda: TODAY)
    desk.quote("AAPL", 230, 230)
    desk.quote(CALL, 7, 7)
    desk.quote(PUT, 6, 6)
    return desk


def at(found, price):
    return next(p for p in found.points if p.price == pytest.approx(price))


def look(desk, on=EXPIRY, volatility=0):
    return desk.engine.what_if("AAPL", on, volatility)


def test_at_expiry_only_the_strike_matters(held):
    held.send("BUY", 100, "AAPL")
    held.send("SELL", 2, CALL)
    found = look(held)
    assert (found.spot, found.last_expiry) == (230, EXPIRY)
    assert at(found, 230).later == pytest.approx(1400)  # both sold ones expire
    top = found.points[-1]
    assert top.later == pytest.approx(1400 - 100 * (top.price - 230))
    assert found.points[0].price < 230 * 0.86


def test_nothing_changes_if_nothing_moves(held):
    held.send("BUY", 100, "AAPL")
    held.send("SELL", 1, CALL)
    held.send("BUY", 3, PUT)
    for on in (TODAY, EXPIRY):
        assert at(look(held, on), 230).now == pytest.approx(0, abs=0.01)
    assert at(look(held, TODAY), 230).later == pytest.approx(0, abs=0.01)


def test_time_costs_and_volatility_pays_those_who_bought(held):
    held.send("BUY", 1, CALL)
    soon, later = (at(look(held, TODAY + timedelta(days=n)), 230).later for n in (5, 25))
    assert later < soon < 0
    assert at(look(held, volatility=5), 230).now > 0
    # It agrees with what the options say about a small move and one day.
    a = held.engine.analytics[CALL]
    assert at(look(held, TODAY + timedelta(days=1)), 230).later == pytest.approx(a.theta * 100, rel=0.05)


def test_an_option_that_expires_first_counts_as_it_ended(held):
    later = "AAPL 270219 230C"
    held.quote(later, 10, 10)
    held.send("SELL", 1, CALL)
    held.send("BUY", 1, later)
    found = look(held)
    assert found.last_expiry == date(2027, 2, 19)
    assert at(found, 230).later > 0  # one is worthless, and the other is not


def test_through_the_api():
    with TestClient(create_app(seed=1), base_url="http://127.0.0.1:8000") as client:
        ask = {"stock": "AAPL", "on": "2027-01-15"}
        assert client.get("/api/what-if", params=ask).status_code == 404
        client.post("/api/orders", json={"client_order_id": "a", "symbol": "AAPL", "side": "BUY",
                                         "type": "MARKET", "quantity": "10"})  # fmt: skip
        found = client.get("/api/what-if", params=ask).json()
    first = found["points"][0]
    assert first["now"] == first["later"] == pytest.approx(10 * (first["price"] - found["spot"]))
    assert found["last_expiry"] is None and D(found["spot"]) > 0
