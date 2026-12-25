from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D

import pytest
from pydantic import ValidationError

from ems.domain import AssetClass
from ems.risk import limits_json
from ems.store import Store
from tests.conftest import Desk


def limit(desk, asset, **changes):
    limits = desk.engine.limits
    by_asset = {**limits.by_asset, asset: replace(limits.by_asset[asset], **changes)}
    desk.engine.limits = replace(limits, by_asset=by_asset)


def test_order_value_limit(desk):
    desk.quote("AAPL", 100, 100)
    assert desk.send("BUY", 10_000, "AAPL").status == "FILLED"
    order = desk.send("BUY", 10_001, "AAPL")
    assert order.reason == "Order value $1,000,100 is over the $1,000,000 limit"


def test_position_limit_counts_open_orders_and_allows_reducing(desk):
    limit(desk, AssetClass.EQUITY, max_position_usd=D(10_000))
    desk.quote("AAPL", 100, 100)
    desk.send("BUY", 60, "AAPL")
    assert desk.send("BUY", 30, "AAPL", "LIMIT", limit_price=99).status == "WORKING"
    assert "Position could reach $12,000" in desk.send("BUY", 30, "AAPL").reason

    desk.quote("AAPL", 200, 200)  # now over the limit, but selling must still work
    assert desk.send("SELL", 10, "AAPL").status == "FILLED"


def test_a_flip_to_a_large_short_is_caught(desk):
    limit(desk, AssetClass.EQUITY, max_position_usd=D(10_000))
    desk.quote("AAPL", 100, 100)
    desk.send("BUY", 100, "AAPL")
    assert "Position could reach $15,000" in desk.send("SELL", 250, "AAPL").reason


def test_price_collar_only_stops_aggressive_prices(desk):
    desk.quote("AAPL", 100, 100)
    assert "through the market" in desk.send("BUY", 1, "AAPL", "LIMIT", limit_price=106).reason
    assert "through the market" in desk.send("SELL", 1, "AAPL", "LIMIT", limit_price=94).reason
    assert desk.send("BUY", 1, "AAPL", "LIMIT", limit_price=50).status == "WORKING"


def test_gross_exposure_spans_products_but_not_repo(desk):
    desk.engine.limits = replace(desk.engine.limits, max_gross_usd=D(1_500_000))
    desk.quote("AAPL", 100, 100)
    desk.quote("UST 2Y", 100, 100)
    desk.quote("REPO GC O/N", 3.7, 3.7)
    assert desk.send("BUY", 10_000, "AAPL").status == "FILLED"
    assert desk.send("BUY", 50_000_000, "REPO GC O/N").status == "FILLED"
    assert desk.send("SELL", 1_000_000, "UST 2Y").reason.startswith("Gross exposure")


def test_dv01_limit(desk):
    desk.engine.limits = replace(desk.engine.limits, max_gross_dv01=D(1000))
    desk.quote("UST 30Y", 100, 100)
    assert desk.send("BUY", 100_000, "UST 30Y").status == "FILLED"
    assert desk.send("BUY", 1_000_000, "UST 30Y").reason.startswith("Gross DV01")


def test_missing_and_stale_quotes(desk):
    assert desk.send("BUY", 1, "AAPL").reason == "No market data"
    desk.quote("AAPL", 100, 100)
    q = desk.engine.quotes["AAPL"]
    desk.engine.quotes["AAPL"] = replace(q, ts=q.ts - timedelta(seconds=11))
    assert desk.send("BUY", 1, "AAPL").reason == "Market data is stale"


def test_kill_switch_cancels_and_blocks(desk):
    desk.quote("AAPL", 100, 100)
    working = desk.send("BUY", 1, "AAPL", "LIMIT", limit_price=90)
    desk.engine.set_kill_switch(True)
    assert working.status == "CANCELED"
    assert desk.send("BUY", 1, "AAPL").reason == "Kill switch is on"
    desk.engine.set_kill_switch(False)
    assert desk.send("BUY", 1, "AAPL").status == "FILLED"


def test_changed_limits_are_kept_and_must_be_complete(tmp_path):
    desk = Desk(Store(tmp_path / "x.db"))
    limits = replace(desk.engine.limits, max_gross_usd=D(500))
    desk.engine.set_limits(limits)
    desk.engine.store.close()
    assert Desk(Store(tmp_path / "x.db")).engine.limits == limits
    with pytest.raises(ValidationError, match="No limits given for"):
        limits_json.validate_python({"by_asset": {}})
    with pytest.raises(ValidationError):
        limits_json.validate_python({"max_gross_usd": -1})


def test_usage_counts_open_orders(desk):
    desk.quote("AAPL", 100, 100)
    desk.quote("SPY", 600, 600)
    desk.send("SELL", 10, "SPY")
    desk.send("BUY", 100, "AAPL", "LIMIT", limit_price=90)
    usage = desk.engine.risk_usage()
    assert usage.gross_usd == 16_000
    assert usage.by_asset[AssetClass.EQUITY].symbol == "AAPL"
