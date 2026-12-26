from datetime import date, timedelta

from fastapi.testclient import TestClient

from ems import dates
from ems.app import Simulation, create_app
from ems.domain import OrderRequest
from ems.store import BACKUPS_KEPT, Store


def buy(simulation, id):
    request = OrderRequest(client_order_id=id, symbol="AAPL", side="BUY", type="MARKET", quantity=1)
    assert simulation.engine.submit(request).status == "FILLED"


def test_a_copy_for_each_day_that_can_be_used_again(tmp_path, monkeypatch):
    today = date(2026, 12, 14)
    monkeypatch.setattr(dates, "trade_date", lambda: today)
    simulation = Simulation(1, Store(tmp_path / "mango.db"))
    buy(simulation, "a")
    simulation.tick()
    today = date(2026, 12, 15)
    simulation.tick()
    buy(simulation, "b")
    simulation.tick()
    first, second = simulation.store.backups()
    assert (first.name, second.name) == ("mango-2026-12-14.db", "mango-2026-12-15.db")
    again = Simulation(1, Store(second))  # from before the second order
    assert again.engine.positions["AAPL"].quantity == 1
    assert simulation.engine.positions["AAPL"].quantity == 2


def test_only_old_copies_of_this_account_go(tmp_path):
    store = Store(tmp_path / "mango.db")
    (tmp_path / "backups").mkdir()
    others = ["mango-mine.db", "mango-2020-01-01-before.db", "alpaca-paper-2020-01-01.db", "notes.txt"]
    for name in others:
        (tmp_path / "backups" / name).write_text("mine")
    days = [date(2026, 12, 1) + timedelta(days=n) for n in range(BACKUPS_KEPT + 3)]
    for day in days:
        store.back_up(day)
    assert [p.name for p in store.backups()] == [f"mango-{day}.db" for day in days[3:]]
    assert all((tmp_path / "backups" / name).read_text() == "mine" for name in others)


def test_a_failed_backup_does_not_stop_trading(tmp_path):
    (tmp_path / "backups").write_text("a file where the folder should be")
    simulation = Simulation(1, Store(tmp_path / "mango.db"))
    buy(simulation, "a")
    assert simulation.store.backups() == []


def test_where_they_are(tmp_path):
    app = create_app(seed=1, store=Store(tmp_path / "mango.db"))
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        found = client.get("/api/backups").json()
    assert found["folder"] == str(tmp_path / "backups") and len(found["files"]) == 1
    with TestClient(create_app(seed=1), base_url="http://127.0.0.1:8000") as client:
        assert client.get("/api/backups").json() is None
