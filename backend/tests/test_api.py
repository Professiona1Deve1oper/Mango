import csv
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
from fastapi import WebSocketDisconnect
from fastapi.testclient import TestClient

from ems import app
from ems.app import Simulation, Span, create_app
from ems.domain import OrderRequest
from ems.market_data import SimulatedMarket
from ems.store import Store

LOCAL = "http://127.0.0.1:8000"
STREAM = "ws://127.0.0.1:8000/ws"


@pytest.fixture
def client():
    with TestClient(create_app(seed=1), base_url=LOCAL) as c:
        yield c


def order(symbol="AAPL", **changes):
    return {"client_order_id": "a", "symbol": symbol, "side": "BUY", "type": "MARKET",
            "quantity": "1", **changes}  # fmt: skip


def test_order_round_trip(client):
    placed = client.post("/api/orders", json=order()).json()
    assert placed["status"] == "FILLED"
    snapshot = client.get("/api/snapshot").json()
    assert snapshot["orders"][0]["id"] == placed["id"]
    assert snapshot["positions"][0]["symbol"] == "AAPL"
    assert len(snapshot["market"]) == len(client.get("/api/instruments").json())


def test_errors(client):
    assert client.post("/api/orders", json=order(quantity="0")).status_code == 422
    assert client.post("/api/orders/nope/cancel").status_code == 404
    client.post("/api/orders", json=order())
    assert client.post("/api/orders", json=order(quantity="2")).status_code == 409


def test_notes(client):
    placed = client.post("/api/orders", json=order()).json()
    path = f"/api/orders/{placed['id']}/note"
    assert client.put(path, json={"note": " Why, = quoted, \"so\" "}).status_code == 200
    assert client.get("/api/snapshot").json()["orders"][0]["note"] == 'Why, = quoted, "so"'
    rows = list(csv.DictReader(client.get("/api/export/orders.csv").text.splitlines()))
    assert rows[0]["note"] == 'Why, = quoted, "so"'
    assert client.put(path, json={"note": "x" * 501}).status_code == 422
    assert client.put("/api/orders/nope/note", json={"note": "x"}).status_code == 404


def test_finding_orders_and_fills(client):
    def find(what, words):
        return [o.get("id") or o["order_id"] for o in
                client.get(f"/api/find/{what}", params={"words": words}).json()]  # fmt: skip

    def send(id, **changes):
        return client.post("/api/orders", json=order(client_order_id=id, **changes)).json()["id"]

    first = send("1")
    resting = send("2", type="LIMIT", limit_price="1")
    client.post(f"/api/orders/{resting}/cancel")
    sold = send("3", symbol="SPY", side="SELL")
    client.put(f"/api/orders/{first}/note", json={"note": "After Earnings"})
    assert find("orders", "") == [sold, resting, first]
    assert find("orders", "apple") == [resting, first]
    assert find("orders", "aapl cancelled") == [resting]
    assert find("orders", "EARNINGS buy") == find("fills", "earnings") == [first]
    assert find("fills", "sell spy") == [sold]
    assert find("orders", "apple sell") == find("fills", "nothing like it") == []


def test_longer_charts_survive_a_restart(monkeypatch):
    clock = [datetime(2026, 12, 14, 15, tzinfo=UTC)]
    tick = SimulatedMarket.tick
    monkeypatch.setattr(app, "now", lambda: clock[0])
    monkeypatch.setattr(
        SimulatedMarket, "tick", lambda *args: [replace(q, ts=clock[0]) for q in tick(*args)]
    )
    store = Store()
    sim = Simulation(seed=1, store=store)
    for _ in range(3 * 24 * 4):  # three days, a quarter of an hour at a time
        clock[0] += timedelta(minutes=15)
        sim.tick()
    assert len(sim.past_prices("AAPL", Span.WEEK)) == 289
    again = Simulation(seed=2, store=store)
    day = again.past_prices("AAPL", Span.DAY)
    assert 96 <= len(day) <= 98
    assert day == sorted(day)
    hour = again.past_prices("AAPL", Span.HOUR)
    assert len(hour) >= 4 and hour == sorted(hour)
    clock[0] += timedelta(days=8)
    again.tick()
    assert len(again.past_prices("AAPL", Span.WEEK)) == 1
    assert again.past_prices("nope", Span.WEEK) == []


def test_watchlist():
    store = Store()

    def watch(client, symbol, watched=True):
        body = {"symbol": symbol, "watched": watched}
        return client.put("/api/watchlist", json=body).status_code

    sim = Simulation(seed=1, store=store)
    with TestClient(create_app(seed=1), base_url=LOCAL) as client:
        assert [watch(client, s) for s in ("EUR/USD", "AAPL", "EUR/USD", "nope")] == [204, 204, 204, 404]
        assert client.get("/api/snapshot").json()["watchlist"] == ["AAPL", "EUR/USD"]
        assert watch(client, "AAPL", False) == watch(client, "AAPL", False) == 204
        assert client.get("/api/snapshot").json()["watchlist"] == ["EUR/USD"]
    sim.watchlist = ["AAPL 200101 100C"]  # long gone
    sim.watch("SPY", True)
    assert Simulation(seed=1, store=store).watchlist == ["SPY"]


def test_history_grows_and_unknown_symbols_are_empty():
    sim = Simulation(seed=1)
    for _ in range(8):
        sim.tick()
    assert len(sim.history["EUR/USD"]) == 3
    with TestClient(create_app(seed=1), base_url=LOCAL) as client:
        assert len(client.get("/api/history", params={"symbol": "EUR/USD"}).json()) >= 1
        assert client.get("/api/history", params={"symbol": "nope"}).json() == []


def test_csv_export(client):
    client.post("/api/orders", json=order(quantity="1000"))
    for name in ("positions", "orders", "fills", "events"):
        response = client.get(f"/api/export/{name}.csv")
        assert response.headers["content-type"].startswith("text/csv")
        rows = list(csv.DictReader(response.text.splitlines(), restkey="extra"))
        assert (len(rows) >= 1) == (name != "events")
        assert all("extra" not in row for row in rows)
        if name in ("positions", "orders"):
            assert rows[0]["quantity"].isdigit()
    assert client.get("/api/export/secrets.csv").status_code == 422


def test_basket(client):
    basket = [
        order(client_order_id="1"),
        order(client_order_id="2", quantity="900000"),
        order("SPY", client_order_id="3", side="SELL"),
    ]
    reasons = client.post("/api/basket/check", json=basket).json()
    assert [bool(r) for r in reasons] == [False, True, False]
    assert client.get("/api/snapshot").json()["orders"] == []

    sent = client.post("/api/basket", json=basket).json()
    assert [o["status"] for o in sent] == ["FILLED", "REJECTED", "FILLED"]
    # Sent again after a lost answer: nothing trades twice.
    again = client.post("/api/basket", json=basket).json()
    assert [o["id"] for o in again] == [o["id"] for o in sent]
    assert client.post("/api/basket", json=[basket[0]] * 2).status_code == 422


def test_deposits_and_withdrawals(client):
    def send(amount):
        return client.post("/api/transfers", json={"amount": amount})

    before = D(client.get("/api/snapshot").json()["funds"]["cash"])
    assert send("250.50").status_code == 200
    assert send("-100").status_code == 200
    snapshot = client.get("/api/snapshot").json()
    assert D(snapshot["funds"]["cash"]) == before + D("150.50")
    assert [D(t["amount"]) for t in snapshot["transfers"][:2]] == [-100, D("250.50")]
    assert send("-99999999").status_code == 409
    for bad in ("0", "1.001", "NaN", "lots"):
        assert send(bad).status_code == 422


def test_other_websites_are_refused(client):
    elsewhere = {"origin": "https://example.com"}
    assert client.post("/api/cancel-all", headers=elsewhere).status_code == 403
    assert client.get("/api/snapshot", headers={"host": "example.com"}).status_code == 403
    assert client.post("/api/cancel-all", headers={"origin": LOCAL}).status_code == 204
    # A page on another local port is another site too.
    other_port = {"origin": "http://127.0.0.1:9999"}
    assert client.post("/api/cancel-all", headers=other_port).status_code == 403
    with pytest.raises(WebSocketDisconnect), client.websocket_connect(STREAM, headers=elsewhere):
        pass


def test_stream_sends_updates(client):
    with client.websocket_connect(STREAM) as ws:
        first, second = ws.receive_json(mode="binary"), ws.receive_json(mode="binary")
    assert first["market"] != second["market"]


def test_every_instrument_trades_through_many_ticks():
    sim = Simulation(seed=7)
    for n, (symbol, i) in enumerate(sim.listed.items()):
        placed = sim.engine.submit(
            OrderRequest(client_order_id=str(n), symbol=symbol, side="BUY", type="MARKET",
                         quantity=i.lot)
        )  # fmt: skip
        assert placed.status == "FILLED", (symbol, placed.reason)
    for _ in range(300):
        sim.tick()
    assert all(q.bid < q.ask for q in sim.engine.quotes.values())
    assert len(sim.snapshot().positions) == len(sim.listed)
