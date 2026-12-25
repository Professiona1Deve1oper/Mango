from decimal import Decimal as D

import pytest
from pydantic import ValidationError

from ems.domain import ExecutionReport, ReportKind
from ems.engine import DuplicateOrder


def test_market_order_fills_at_the_opposing_price(desk):
    desk.quote("AAPL", 229.99, 230.01)
    order = desk.send("BUY", 100, "AAPL")
    assert (order.status, order.average_price) == ("FILLED", D("230.01"))


def test_large_order_fills_in_pieces_and_averages(desk):
    desk.quote("AAPL", 99, 100, size=60)
    order = desk.send("BUY", 100, "AAPL")
    assert (order.status, order.filled_quantity) == ("PARTIALLY_FILLED", 60)
    desk.quote("AAPL", 104, 105, size=60)
    assert (order.status, order.average_price) == ("FILLED", D(102))


def test_orders_share_the_displayed_size(desk):
    desk.quote("AAPL", 99, 100, size=100)
    first, second = desk.send("BUY", 80, "AAPL"), desk.send("BUY", 80, "AAPL")
    assert (first.filled_quantity, second.filled_quantity) == (80, 20)


def test_limit_order_waits_for_its_price(desk):
    desk.quote("AAPL", 99, 100)
    order = desk.send("BUY", 10, "AAPL", "LIMIT", limit_price=98)
    assert order.status == "WORKING"
    desk.quote("AAPL", 97, 98)
    assert (order.status, order.average_price) == ("FILLED", 98)


def test_stop_order_triggers_then_fills(desk):
    desk.quote("AAPL", 100, 101)
    order = desk.send("SELL", 10, "AAPL", "STOP", stop_price=95)
    assert order.status == "WORKING"
    desk.quote("AAPL", 94, 95)
    assert (order.status, order.average_price) == ("FILLED", 94)


def test_ioc_and_fok(desk):
    desk.quote("AAPL", 99, 100, size=50)
    fok = desk.send("BUY", 80, "AAPL", time_in_force="FOK")
    assert (fok.status, fok.filled_quantity) == ("CANCELED", 0)
    ioc = desk.send("BUY", 80, "AAPL", time_in_force="IOC")
    assert (ioc.status, ioc.filled_quantity) == ("CANCELED", 50)


def test_cancel(desk):
    desk.quote("AAPL", 99, 100)
    order = desk.send("BUY", 10, "AAPL", "LIMIT", limit_price=98)
    desk.engine.cancel(order.id)
    assert order.status == "CANCELED"
    desk.quote("AAPL", 90, 91)
    assert order.filled_quantity == 0


def test_resending_an_order_does_not_trade_twice(desk):
    desk.quote("AAPL", 99, 100)
    first = desk.send("BUY", 10, "AAPL", client_order_id="x")
    assert desk.send("BUY", 10, "AAPL", client_order_id="x") is first
    assert len(desk.engine.fills) == 1
    with pytest.raises(DuplicateOrder):
        desk.send("BUY", 20, "AAPL", client_order_id="x")


def test_fills_crossing_with_a_cancel_and_duplicates(desk):
    """A real venue may fill an order while a cancel is in flight."""
    desk.quote("AAPL", 99, 100)
    desk.venues["EQUITY"].cancel = lambda order: None  # a venue slow to answer
    order = desk.send("BUY", 10, "AAPL", "LIMIT", limit_price=98)
    desk.engine.cancel(order.id)
    assert order.status == "PENDING_CANCEL"

    fill = ExecutionReport(ReportKind.FILL, order.id, "e1", D(4), D(98))
    desk.engine.on_report(fill)
    desk.engine.on_report(fill)  # sent twice
    assert (order.status, order.filled_quantity) == ("PENDING_CANCEL", 4)

    desk.engine.on_report(ExecutionReport(ReportKind.CANCELED, order.id))
    desk.engine.on_report(ExecutionReport(ReportKind.FILL, order.id, "e2", D(1), D(98)))
    assert (order.status, desk.position("AAPL").quantity) == ("CANCELED", 5)


def test_rejected_cancel_puts_the_order_back_to_work(desk):
    desk.quote("AAPL", 99, 100)
    order = desk.send("BUY", 10, "AAPL", "LIMIT", limit_price=98)
    desk.venues["EQUITY"].cancel = lambda o: desk.engine.on_report(
        ExecutionReport(ReportKind.CANCEL_REJECTED, o.id, reason="Too late")
    )
    desk.engine.cancel(order.id)
    assert order.status == "WORKING"


def test_venue_failure_rejects_the_order(desk):
    desk.quote("AAPL", 99, 100)

    def fail(order):
        raise ConnectionError

    desk.venues["EQUITY"].submit = fail
    assert desk.send("BUY", 10, "AAPL").status == "REJECTED"


def test_position_through_add_reduce_and_flip(desk):
    desk.quote("AAPL", 100, 100.01)
    desk.quote("AAPL", 100, 100)
    desk.send("BUY", 100, "AAPL")
    desk.quote("AAPL", 110, 110)
    desk.send("BUY", 100, "AAPL")
    assert desk.position("AAPL").average_price == 105
    desk.quote("AAPL", 120, 120)
    desk.send("SELL", 300, "AAPL")
    p = desk.position("AAPL")
    assert (p.quantity, p.average_price, p.realized) == (-100, 120, 3000)
    desk.quote("AAPL", 115, 115)
    assert desk.position("AAPL").unrealized == 500


@pytest.mark.parametrize(
    "bad",
    [
        {"type": "LIMIT"},
        {"type": "LIMIT", "limit_price": 1, "limit_yield": 4},
        {"type": "MARKET", "limit_price": 1},
        {"type": "STOP"},
        {"quantity": 0},
        {"quantity": -5},
        {"quantity": "NaN"},
        {"quantity": "1e400"},
    ],
)
def test_malformed_requests_are_refused(desk, bad):
    with pytest.raises(ValidationError):
        desk.send(**{"side": "BUY", "quantity": 1, "symbol": "AAPL", **bad})
