import time
from decimal import Decimal as D

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from ems.alerts import AlertBook, AlertRefused, AlertRequest, Measure
from ems.app import create_app
from ems.store import Store
from tests.conftest import Desk


def test_alerts_go_off_once_from_either_side_and_are_kept(tmp_path):
    desk = Desk(Store(tmp_path / "x.db"))
    book = AlertBook(desk.engine.store)
    quotes = desk.engine.quotes
    with pytest.raises(AlertRefused, match="No market data"):
        book.add(AlertRequest(symbol="AAPL", price=1), quotes)

    desk.quote("AAPL", 99, 101)
    with pytest.raises(AlertRefused, match="already there"):
        book.add(AlertRequest(symbol="AAPL", price=100), quotes)
    above = book.add(AlertRequest(symbol="AAPL", price=105), quotes)
    below = book.add(AlertRequest(symbol="AAPL", price=95), quotes)
    book.tick(quotes)
    assert not any(a.reached_at for a in book.alerts)

    desk.quote("AAPL", 105, 107)
    book.tick(quotes)
    assert [a.id for a in book.alerts if a.reached_at] == [above.id]
    first_time = book.alerts[0].reached_at
    desk.quote("AAPL", 107, 109)
    book.tick(quotes)
    assert book.alerts[0].reached_at == first_time

    again = AlertBook(desk.engine.store)
    assert again.alerts == book.alerts
    again.remove(below.id)
    assert again.add(AlertRequest(symbol="AAPL", price=D("1.5")), quotes).id not in {above.id, below.id}


def test_alerts_on_the_account(tmp_path):
    desk = Desk(Store(tmp_path / "x.db"))
    book = AlertBook(desk.engine.store)
    figures = {Measure.TODAY: D(-100), Measure.EQUITY: D(1000), Measure.AVAILABLE: D(500)}

    def add(measure, amount):
        return book.add(AlertRequest(measure=measure, amount=amount), {}, account=figures)

    loss, gain, equity = add("TODAY", -5000), add("TODAY", 0), add("EQUITY", 900)
    assert (loss.rising, gain.rising, equity.rising) == (False, True, False)
    with pytest.raises(AlertRefused, match="amount is already there"):
        add("AVAILABLE", 500)
    assert book.waiting_for() == set() and book.watches_account
    book.drop(lambda symbol: True)
    book.tick({}, figures)
    assert len(book.alerts) == 3 and not any(a.reached_at for a in book.alerts)
    book.tick({}, figures | {Measure.TODAY: D(-5000)})
    assert [a.id for a in AlertBook(desk.engine.store).alerts if a.reached_at] == [loss.id]


def test_an_alert_is_about_one_thing():
    for wrong in ({}, {"symbol": "AAPL"}, {"measure": "TODAY"}, {"symbol": "AAPL", "amount": 1},
                  {"symbol": "AAPL", "price": 1, "measure": "TODAY", "amount": 1},
                  {"symbol": "AAPL", "price": -1}):  # fmt: skip
        with pytest.raises(ValidationError):
            AlertRequest(**wrong)


def test_the_days_loss_sets_one_off():
    with TestClient(create_app(seed=1), base_url="http://127.0.0.1:8000") as client:
        def alerts():
            return client.get("/api/snapshot").json()["alerts"]

        for ask in ({"measure": "TODAY", "amount": -1}, {"measure": "EQUITY", "amount": 1}):
            assert client.post("/api/alerts", json=ask).status_code == 200
        client.post("/api/orders", json={"client_order_id": "a", "symbol": "AAPL", "side": "BUY",
                                         "type": "MARKET", "quantity": "4000"})  # fmt: skip
        until = time.monotonic() + 5
        while not any(a["reached_at"] for a in alerts()) and time.monotonic() < until:
            time.sleep(0.05)
        assert [a["measure"] for a in alerts() if a["reached_at"]] == ["TODAY"]
