"""Futures come with a later contract to roll into."""

from datetime import date, timedelta
from decimal import Decimal as D

from ems import dates
from ems.domain import OrderRequest
from ems.instruments import build_catalog
from ems.market_data import SimulatedMarket


def futures(today):
    return [i for i in build_catalog(today).values() if i.asset_class in ("FUTURE", "YIELD")]


def test_two_contracts_of_each_all_year(monkeypatch):
    for n in range(0, 400, 3):
        today = date(2026, 1, 2) + timedelta(days=n)
        listed = futures(today)
        assert len(listed) == 8
        for first, second in zip(listed[::2], listed[1::2], strict=True):
            assert first.symbol[:-2] == second.symbol[:-2] and first.symbol != second.symbol
            assert today + timedelta(days=5) <= first.expiry < second.expiry


def test_prices_do_not_jump_when_a_contract_leaves_the_list(monkeypatch):
    """What was the later contract keeps its price as it becomes the first one."""
    market = SimulatedMarket(1)
    later = next(i for i in futures(date(2026, 12, 11)) if i.symbol == "ESH7")
    seen = []
    for day in (11, 14, 15):
        monkeypatch.setattr(dates, "trade_date", lambda day=day: date(2026, 12, day))
        seen.append(market.tick([later])[0].mid)
    assert max(seen) / min(seen) < D("1.005")


def test_rolling_moves_the_position_at_once(desk, monkeypatch):
    first, second = (i.symbol for i in futures(dates.trade_date()) if i.symbol.startswith("CL"))
    desk.quote(first, 70, 70)
    desk.quote(second, 71, 71)
    desk.send("BUY", 5, first)
    desk.engine.submit_together([
        OrderRequest(client_order_id=side, symbol=s, side=side, type="MARKET", quantity=5)
        for side, s in (("SELL", first), ("BUY", second))
    ])  # fmt: skip
    assert {s: p.quantity for s, p in desk.engine.positions.items()} == {first: 0, second: 5}
