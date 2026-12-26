from decimal import Decimal as D
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ems.app import create_app
from ems.store import Store

LOCAL = "http://127.0.0.1:8000"


def order(id, **changes):
    return {"client_order_id": id, "symbol": "AAPL", "side": "BUY", "type": "MARKET",
            "quantity": "100", **changes}  # fmt: skip


def test_a_new_account_and_a_copy_of_the_old_one(tmp_path):
    path = tmp_path / "mango.db"
    with TestClient(create_app(seed=1, store=Store(path)), base_url=LOCAL) as client:
        client.post("/api/orders", json=order("a"))
        client.post("/api/orders", json=order("b", type="LIMIT", limit_price="1"))
        client.post("/api/algos", json={"client_order_id": "c", "strategy": "TWAP", "symbol": "SPY",
                                        "side": "BUY", "quantity": "100", "minutes": 5, "slices": 5})  # fmt: skip
        client.put("/api/watchlist", json={"symbol": "SPY", "watched": True})
        client.post("/api/alerts", json={"symbol": "AAPL", "price": "1"})
        before = client.get("/api/snapshot").json()
        assert len(before["orders"]) >= 2 and before["algos"]

        copy = client.post("/api/start-over", json={"cash": "50000"}).json()
        after = client.get("/api/snapshot").json()
        assert D(after["funds"]["cash"]) == D(after["funds"]["equity"]) == 50_000
        for nothing in ("orders", "fills", "positions", "algos", "closed_trades", "settlements"):
            assert after[nothing] == [], nothing
        assert len(after["days"]) == 1 and D(after["days"][0]["total"]) == 0
        for kept in ("limits", "watchlist", "alerts"):
            assert after[kept] == before[kept], kept
        mids = [
            {m["quote"]["symbol"]: float(m["quote"]["bid"]) for m in s["market"]}
            for s in (before, after)
        ]
        assert mids[1]["AAPL"] == pytest.approx(mids[0]["AAPL"], rel=0.01)

        # The market goes on, and trades reach the new account.
        assert client.post("/api/orders", json=order("a")).json()["status"] == "FILLED"
        assert client.get("/api/snapshot").json()["positions"][0]["quantity"] == "100"

    with TestClient(create_app(seed=1, store=Store(path)), base_url=LOCAL) as client:
        again = client.get("/api/snapshot").json()
        assert D(again["funds"]["paid_in"]) == 50_000 and len(again["orders"]) == 1
    with TestClient(create_app(seed=1, store=Store(Path(copy))), base_url=LOCAL) as client:
        old = client.get("/api/snapshot").json()
        assert D(old["funds"]["paid_in"]) == 10_000_000
        assert {o["id"] for o in old["orders"]} == {o["id"] for o in before["orders"]}


def test_nothing_is_lost_if_the_copy_fails(tmp_path, monkeypatch):
    store = Store(tmp_path / "mango.db")
    with TestClient(create_app(seed=1, store=store), base_url=LOCAL) as client:
        client.post("/api/orders", json=order("a"))
        store.path = tmp_path / "missing" / "mango.db"
        assert client.post("/api/start-over", json={"cash": "50000"}).status_code == 500
        assert len(client.get("/api/snapshot").json()["orders"]) == 1
        assert client.post("/api/orders", json=order("b")).json()["status"] == "FILLED"


@pytest.mark.parametrize("cash", ["0", "-5", "999", "1000.001", "x"])
def test_amounts_that_make_no_sense(cash):
    with TestClient(create_app(seed=1), base_url=LOCAL) as client:
        assert client.post("/api/start-over", json={"cash": cash}).status_code == 422
