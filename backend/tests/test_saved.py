import pytest
from fastapi.testclient import TestClient

from ems.app import create_app
from ems.saved import MOST, Saved, TooMany
from ems.store import Store


def client(store=None):
    return TestClient(create_app(seed=1, store=store), base_url="http://127.0.0.1:8000")


def test_items_are_kept_replaced_and_removed(tmp_path):
    store = Store(tmp_path / "x.db")
    saved = Saved(store, "k", str)
    saved.put("a", "1")
    saved.put("b", "2")
    saved.put("a", "3")
    assert Saved(store, "k", str).items == {"a": "3", "b": "2"}
    saved.remove("a")
    saved.remove("a")
    assert Saved(store, "k", str).items == {"b": "2"}


def test_there_is_a_limit_but_replacing_always_works():
    saved = Saved(Store(), "k", str)
    for n in range(MOST):
        saved.put(str(n), "x")
    with pytest.raises(TooMany):
        saved.put("more", "x")
    saved.put("0", "y")
    assert saved.items["0"] == "y"


def test_baskets_through_the_api():
    with client() as c:
        text = "buy, 100, AAPL"
        assert c.put("/api/baskets", json={"name": " Tech / big ", "text": text}).status_code == 204
        assert c.put("/api/baskets", json={"name": "  ", "text": text}).status_code == 422
        assert c.get("/api/baskets").json() == [{"name": "Tech / big", "text": text}]
        c.post("/api/start-over", json={"cash": "1000"})
        assert len(c.get("/api/baskets").json()) == 1
        assert c.delete("/api/baskets", params={"name": "Tech / big"}).status_code == 204
        assert c.get("/api/baskets").json() == []


def test_own_stress_scenarios(tmp_path):
    path = tmp_path / "x.db"
    own = {"name": "Bad week", "shock": {"stocks_pct": -7, "yields_bp": 40}}

    def names(c):
        return [r["name"] for r in c.get("/api/snapshot").json()["stress"]]

    with client(Store(path)) as c:
        before = names(c)
        assert c.put("/api/scenarios", json={**own, "name": "Crisis"}).status_code == 409
        assert c.put("/api/scenarios", json={**own, "shock": {"stocks_pct": -99}}).status_code == 422
        assert c.put("/api/scenarios", json=own).status_code == 204
        c.post("/api/orders", json={"client_order_id": "a", "symbol": "AAPL", "side": "BUY",
                                    "type": "MARKET", "quantity": "100"})  # fmt: skip
        found = c.get("/api/snapshot").json()
        assert found["own_scenarios"] == ["Bad week"]
        assert found["stress"][-1]["shock"]["stocks_pct"] == -7
        assert float(found["stress"][-1]["total"]) < 0
    with client(Store(path)) as c:
        assert names(c) == [*before, "Bad week"]
        assert c.delete("/api/scenarios", params={"name": "Bad week"}).status_code == 204
        assert names(c) == before
