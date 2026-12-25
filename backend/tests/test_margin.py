from datetime import date
from decimal import Decimal as D

import pytest

from ems import dates
from ems.domain import OrderRequest
from ems.engine import STARTING_CASH, TransferRefused
from ems.store import Store
from tests.conftest import Desk


@pytest.fixture
def desk(monkeypatch):
    monkeypatch.setattr(dates, "trade_date", lambda: date(2026, 12, 14))
    desk = Desk()
    desk.quote("AAPL", 230, 230)
    desk.quote("AAPL 270115 230C", 8, 8)
    desk.quote("AAPL 270115 220P", 4, 4)
    desk.quote("ESH7", 6000, 6000)
    desk.quote("UST 10Y", 100, 100)
    desk.quote("REPO GC 1W", "3.60", "3.60")
    desk.quote("USD/JPY", 150, 150)
    return desk


def cash_change(desk):
    return desk.engine.funds().cash - STARTING_CASH


def set_cash(desk, amount):
    desk.engine.transfer(D(amount) - desk.engine.funds().cash)


def requirement(desk, symbol):
    """(initial, maintenance) for the whole product."""
    asset = desk.engine.instruments[desk.symbol(symbol)].asset_class
    product = desk.engine.funds().by_asset[asset]
    return product.initial, product.maintenance


@pytest.mark.parametrize(
    ("side", "quantity", "symbol", "cash", "initial", "maintenance"),
    [
        ("BUY", 100, "AAPL", -23_000, 11_500, 5_750),
        ("SELL", 100, "AAPL", 23_000, 11_500, 6_900),
        # Bought options are paid for in full.
        ("BUY", 2, "AAPL 270115 230C", -1_600, 1_600, 1_600),
        # 20% of 230, at the money.
        ("SELL", 1, "AAPL 270115 230C", 800, 4_600, 4_600),
        # 20% of 230, less the 10 it is out of the money.
        ("SELL", 1, "AAPL 270115 220P", 400, 3_600, 3_600),
        # Futures and currencies cost nothing up front.
        ("BUY", 1, "ESH7", 0, 24_000, 21_600),
        ("SELL", 100_000, "USD/JPY", 0, 3_000, 2_000),
        # Borrowed cash arrives, against collateral worth 50,000,000.
        ("BUY", 49_000_000, "REPO GC 1W", 49_000_000, 1_000_000, 1_000_000),
        ("SELL", 49_000_000, "REPO GC 1W", -49_000_000, 1_000_000, 1_000_000),
    ],
)
def test_cash_and_margin(desk, side, quantity, symbol, cash, initial, maintenance):
    assert desk.send(side, quantity, symbol).status == "FILLED"
    assert cash_change(desk) == cash
    assert requirement(desk, symbol) == pytest.approx((initial, maintenance))
    assert desk.engine.funds().equity == STARTING_CASH  # traded at mid, so nothing was lost


def test_a_far_out_of_the_money_short_option_still_needs_a_tenth(desk):
    desk.quote("AAPL", 300, 300)
    desk.quote("AAPL 270115 220P", "0.10", "0.10")
    desk.send("SELL", 1, "AAPL 270115 220P")
    assert requirement(desk, "AAPL 270115 220P") == (2_200, 2_200)


def test_a_bond_costs_its_accrued_interest_too(desk):
    desk.send("BUY", 1_000_000, "UST 10Y")
    accrued = desk.engine.fills[-1].accrued_interest
    assert accrued > 0
    assert cash_change(desk) == -1_000_000 - accrued
    assert requirement(desk, "UST 10Y") == (50_000, 40_000)
    assert desk.engine.funds().equity == pytest.approx(STARTING_CASH, abs=D("0.01"))


def test_gains_on_futures_and_currencies_go_straight_to_cash(desk):
    desk.send("BUY", 1, "ESH7")
    desk.quote("ESH7", 6010, 6010)
    assert cash_change(desk) == 500
    desk.send("SELL", 1, "ESH7")
    assert cash_change(desk) == 500
    desk.send("BUY", 100_000, "USD/JPY")
    desk.quote("USD/JPY", 160, 160)
    assert cash_change(desk) == 500 + 6_250


def test_equity_is_what_was_paid_in_plus_the_result(desk):
    for side, quantity, symbol in (
        ("BUY", 500, "AAPL"), ("SELL", 200, "AAPL"), ("SELL", 3, "AAPL 270115 230C"),
        ("BUY", 2, "ESH7"), ("SELL", 2_000_000, "UST 10Y"), ("SELL", 100_000, "USD/JPY"),
        ("BUY", 3_000_000, "REPO GC 1W"),
    ):  # fmt: skip
        assert desk.send(side, quantity, symbol).status == "FILLED"
    for symbol, price in (
        ("AAPL", 241), ("AAPL 270115 230C", 14), ("ESH7", 5900), ("UST 10Y", "98.5"),
        ("USD/JPY", 155), ("REPO GC 1W", "3.9"),
    ):  # fmt: skip
        desk.quote(symbol, price, price)
    desk.engine.transfer(D(-250_000))
    account = desk.engine.account(desk.engine.position_views())
    funds = desk.engine.funds()
    assert account.net_pnl != 0
    assert funds.equity == pytest.approx(STARTING_CASH - 250_000 + account.net_pnl)


def test_an_order_needs_enough_margin_and_closing_never_does(desk):
    set_cash(desk, 20_000)
    order = desk.send("BUY", 200, "AAPL")
    assert order.reason == "Needs $23,000 of margin, but only $20,000 is available"
    assert desk.send("BUY", 170, "AAPL").status == "FILLED"  # partly on borrowed money
    assert desk.engine.funds().cash == 20_000 - 170 * 230
    assert "but only $450 is available" in desk.send("BUY", 10, "AAPL").reason

    desk.quote("AAPL", 150, 150)  # equity 6,400, needing 6,375 to hold and 12,750 to open
    assert not desk.engine.funds().margin_call
    desk.quote("AAPL", 140, 140)
    funds = desk.engine.funds()
    assert (funds.equity, funds.maintenance, funds.available) == (4_700, 5_950, 0)
    assert funds.margin_call
    assert "only $0 is available" in desk.send("BUY", 1, "AAPL").reason
    assert desk.send("SELL", 100, "AAPL").status == "FILLED"
    assert not desk.engine.funds().margin_call
    # Selling through zero would open a short.
    assert "of margin" in desk.send("SELL", 200, "AAPL").reason


def test_working_orders_set_margin_aside(desk):
    set_cash(desk, 20_000)
    first = desk.send("BUY", 100, "AAPL", "LIMIT", limit_price=220)
    assert first.status == "WORKING"
    assert desk.engine.funds().available == 8_500
    assert desk.engine.funds().maintenance == 0
    assert "$8,500 is available" in desk.send("BUY", 100, "AAPL").reason
    # Only one of a buy and a sell can add to the position.
    assert desk.send("SELL", 100, "AAPL", "LIMIT", limit_price=240).status == "WORKING"
    assert desk.engine.funds().available == 8_500
    desk.engine.cancel(first.id)
    desk.engine.cancel_all()
    assert desk.engine.funds().available == 20_000


def test_a_basket_is_checked_as_a_whole(desk):


    set_cash(desk, 20_000)
    basket = [
        OrderRequest(client_order_id=str(n), symbol="AAPL", side="BUY", type="MARKET", quantity=q)
        for n, q in enumerate((100, 100, 50))
    ]
    reasons = desk.engine.why_not_each(basket)
    assert [bool(r) for r in reasons] == [False, True, False]
    assert [desk.engine.submit(r).status for r in basket] == ["FILLED", "REJECTED", "FILLED"]


def test_only_free_equity_can_be_withdrawn(desk):
    desk.send("BUY", 10_000 // 230 * 100, "AAPL")
    available = desk.engine.funds().available
    with pytest.raises(TransferRefused, match="available to withdraw"):
        desk.engine.transfer(-available - D("0.01"))
    desk.engine.transfer(-available)
    assert desk.engine.funds().available == 0


def test_transfers_survive_a_restart(tmp_path):
    path = tmp_path / "x.db"
    desk = Desk(Store(path))
    desk.engine.transfer(D("1234.56"))
    desk.engine.store.close()
    again = Desk(Store(path)).engine
    assert [t.amount for t in again.transfers] == [STARTING_CASH, D("1234.56")]
    assert again.funds().cash == STARTING_CASH + D("1234.56")


@pytest.mark.parametrize(
    ("symbol", "maintenance"),
    [("UST 2Y", 2), ("UST 5Y", 3), ("UST 10Y", 4), ("UST 30Y", 6)],
)
def test_longer_bonds_need_more(desk, symbol, maintenance):
    desk.quote(symbol, 100, 100)
    desk.send("SELL", 100_000, symbol)
    assert requirement(desk, symbol)[1] == maintenance * 1000


def test_every_product_has_a_rate(desk):
    for symbol, i in desk.instruments.items():
        spot = i.strike or D(100)
        if i.underlying:
            desk.quote(i.underlying, spot, spot)
        desk.quote(symbol, 5, 5)
        for quantity in (D(1), D(-1)):
            needed = desk.engine._margin(symbol, quantity)
            assert 0 < needed.maintenance <= needed.initial, symbol
