from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D

from fastapi.testclient import TestClient

from ems import dates, statement
from ems.app import Day, create_app
from ems.store import Store
from tests.conftest import Desk

MONDAY = datetime(2026, 12, 14, 15, tzinfo=UTC)


def on(desk, when):
    """Move the trades just made to a given time."""
    for n, f in enumerate(desk.engine.fills):
        if f.ts > when + timedelta(days=5):
            desk.engine.fills[n] = replace(f, ts=when + timedelta(seconds=n))


def test_a_past_day_shows_what_was_held_then(monkeypatch):
    monkeypatch.setattr(dates, "trade_date", lambda: date(2026, 12, 16))
    desk = Desk()
    desk.quote("AAPL", 230, 230)
    desk.quote("SPY", 600, 600)
    first = desk.send("BUY", 1_500, "AAPL")
    desk.engine.set_note(first.id, "<b>Cheap</b>")
    on(desk, MONDAY)
    desk.send("SELL", 1_500, "AAPL")
    desk.send("SELL", 10, "SPY")
    on(desk, MONDAY + timedelta(days=1))
    [held] = statement.positions_on(desk.engine, date(2026, 12, 14))
    assert (held.instrument.symbol, held.quantity) == ("AAPL", 1_500)
    [held] = statement.positions_on(desk.engine, date(2026, 12, 15))
    assert (held.instrument.symbol, held.quantity) == ("SPY", -10)

    day = Day(date(2026, 12, 14), D("-7.5"), D(0), D(0), D("7.5"), D("-7.5"))
    page = statement.render(desk.engine, day, simulated=True)
    assert "14 December 2026. " in page
    assert "&lt;b&gt;Cheap&lt;/b&gt;" in page and "<b>" not in page
    assert "−$7.50" in page and "1,500" in page and "SPY" not in page


def test_today():
    with TestClient(create_app(seed=1, store=Store()), base_url="http://127.0.0.1:8000") as client:
        for n, (symbol, size) in enumerate(
            {"AAPL": 100, "EUR/USD": 1000, "UST 10Y": 1000, "REPO GC 1W": 1_000_000}.items()
        ):
            symbol = next(
                i["symbol"] for i in client.get("/api/instruments").json()
                if i["symbol"].startswith(symbol)
            )  # fmt: skip
            sent = client.post(
                "/api/orders",
                json={"client_order_id": str(n), "symbol": symbol, "side": "BUY", "type": "MARKET",
                      "quantity": str(size)},
            ).json()  # fmt: skip
            assert sent["status"] == "FILLED", sent
        funds = client.get("/api/snapshot").json()
        page = client.get(f"/statement/{funds['trade_date']}").text
        assert ", so far. " in page and "Borrow" in page and "Positions now" in page
        assert client.get("/statement/2020-01-02").status_code == 404
        assert client.get("/statement/x").status_code == 422
