from dataclasses import replace
from decimal import Decimal as D

import pytest

from ems.domain import AmendRequest, ExecutionReport, ReportKind
from ems.engine import AmendRefused
from ems.store import Store
from tests.conftest import Desk


@pytest.fixture
def order(desk):
    desk.quote("AAPL", 99, 100)
    return desk.send("BUY", 100, "AAPL", "LIMIT", limit_price=95)


def amend(desk, order, **terms):
    return desk.engine.amend(order.id, AmendRequest(**terms))


def refusal(desk, order, **terms):
    with pytest.raises(AmendRefused) as refused:
        amend(desk, order, **terms)
    assert order.amendment is None
    return str(refused.value)


def test_new_price_takes_effect_at_once(desk, order):
    amend(desk, order, limit_price=100)
    assert (order.status, order.average_price) == ("FILLED", 100)


def test_quantity_is_the_new_total(desk, order):
    desk.quote("AAPL", 94, 95, size=30)
    amend(desk, order, quantity=50)
    desk.quote("AAPL", 94, 95)
    assert (order.status, order.filled_quantity) == ("FILLED", 50)


def test_refusals_leave_the_order_alone(desk, order):
    assert "multiple of 0.01" in refusal(desk, order, limit_price="95.001")
    assert "over the $1,000,000 limit" in refusal(desk, order, quantity=20_000)
    assert "through the market" in refusal(desk, order, limit_price=120)
    assert refusal(desk, order, quantity=100) == "Nothing would change"
    assert "stop" in refusal(desk, order, stop_price=90)
    desk.quote("AAPL", 94, 95, size=30)
    assert "already filled" in refusal(desk, order, quantity=30)
    assert (order.quantity, order.limit_price) == (100, 95)
    desk.engine.cancel(order.id)
    assert "no longer working" in refusal(desk, order, quantity=60)


def test_making_an_order_smaller_ignores_risk_limits(desk, order):
    desk.engine.limits = replace(desk.engine.limits, max_gross_usd=D(1))
    amend(desk, order, quantity=90)
    assert order.quantity == 90


def test_bond_amended_by_yield(desk):
    desk.quote("UST 10Y", 99, 99.5)
    order = desk.send("BUY", 1000, "UST 10Y", "LIMIT", limit_yield="4.20")
    before = order.limit_price
    amend(desk, order, limit_yield="4.30")
    assert order.limit_yield == D("4.30")
    assert order.limit_price < before
    amend(desk, order, limit_price=98)
    assert (order.limit_yield, order.limit_price) == (None, 98)


def test_until_confirmed_both_versions_count_towards_risk(desk, order):
    desk.venues["EQUITY"].amend = lambda order: None  # slow to answer
    amend(desk, order, quantity=300)
    assert desk.engine._worst_case_positions()["AAPL"] == 300
    with pytest.raises(AmendRefused, match="already being changed"):
        amend(desk, order, quantity=400)
    assert order.amendment.quantity == 300

    # It fills past a smaller total before the venue confirms.
    desk.engine.on_report(ExecutionReport(ReportKind.FILL, order.id, "e", D(100), D(95)))
    desk.engine.on_report(ExecutionReport(ReportKind.AMENDED, order.id))
    assert order.status == "FILLED"


def test_unconfirmed_amendment_survives_a_restart(tmp_path):
    desk = Desk(Store(tmp_path / "x.db"))
    desk.quote("AAPL", 99, 100)
    order = desk.send("BUY", 100, "AAPL", "LIMIT", limit_price=95)
    desk.venues["EQUITY"].amend = lambda order: None
    amend(desk, order, quantity=60)
    desk.engine.store.close()

    after = Desk(Store(tmp_path / "x.db"))
    after.quote("AAPL", 99, 100)
    after.engine.resume()
    restored = after.engine.orders[order.id]
    assert (restored.quantity, restored.amendment) == (60, None)
