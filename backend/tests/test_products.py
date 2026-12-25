"""What is different about each asset class."""

from decimal import Decimal as D

import pytest


def test_futures_use_the_contract_multiplier(desk):
    es = desk.find("FUTURE", "ES")
    desk.quote(es, 6000, 6000.25)
    desk.send("BUY", 2, es)
    desk.quote(es, 6010.25, 6010.5)
    desk.send("SELL", 2, es)
    assert desk.position(es).realized == 2 * 10 * 50


def test_option_premium_and_underlying_exposure(desk):
    call = desk.find("OPTION", "AAPL")
    desk.quote("AAPL", 230, 230)
    desk.quote(call, 12, 12.05)
    desk.send("SELL", 3, call)
    desk.quote(call, 9.95, 10)
    p = desk.position(call)
    assert p.exposure == -3 * 100 * 230
    # Hedged once enough stock is held to offset the option's delta.
    delta = desk.engine.analytics[call].delta
    assert p.stock_delta == pytest.approx(p.exposure * D(delta))
    desk.send("BUY", round(300 * delta), "AAPL")
    views = desk.engine.position_views()
    assert abs(desk.engine.account(views).stock_delta) < 230
    assert p.unrealized == pytest.approx(D(3 * 100) * (D(12) - D("9.975")))


def test_option_needs_its_underlying_price(desk):
    call = desk.find("OPTION", "AAPL")
    desk.quote(call, 12, 12.05)
    assert desk.send("BUY", 1, call).reason == "No market data"


def test_bond_fill_records_yield_and_accrued_interest(desk):
    desk.quote("UST 10Y", 100, 100)
    desk.send("BUY", 1_000_000, "UST 10Y")
    fill = desk.engine.fills[0]
    coupon = desk.instruments[desk.symbol("UST 10Y")].coupon
    assert fill.yield_pct == pytest.approx(coupon, abs=D("0.01"))
    assert 0 <= fill.accrued_interest <= coupon / 2 * 10_000
    desk.quote("UST 10Y", 101, 101)
    assert desk.position("UST 10Y").unrealized == 10_000


def test_bond_order_by_yield_is_never_worse_than_asked(desk):
    from ems.analytics import yield_at

    desk.quote("UST 10Y", 99.5, 99.515625)
    bond = desk.instruments[desk.symbol("UST 10Y")]
    buy = desk.send("BUY", 1000, "UST 10Y", "LIMIT", limit_yield="4.10")
    sell = desk.send("SELL", 1000, "UST 10Y", "LIMIT", limit_yield="4.00")
    assert yield_at(bond, buy.limit_price) >= 4.10
    assert yield_at(bond, buy.limit_price + bond.tick) < 4.10
    assert yield_at(bond, sell.limit_price) <= 4.00
    assert buy.limit_price % bond.tick == sell.limit_price % bond.tick == 0


def test_bond_dv01_predicts_the_loss_when_yields_rise(desk):
    from ems.analytics import price_at_yield, yield_at

    desk.quote("UST 10Y", 100, 100)
    desk.send("BUY", 10_000_000, "UST 10Y")
    dv01 = desk.position("UST 10Y").dv01
    bond = desk.instruments[desk.symbol("UST 10Y")]
    higher = D(yield_at(bond, D(100)) + 0.20).quantize(D("0.0001"))
    price = price_at_yield(bond, higher, "SELL")
    desk.quote("UST 10Y", price, price)
    assert desk.position("UST 10Y").unrealized == pytest.approx(-20 * dv01, rel=D("0.03"))


def test_yield_future_gains_when_yields_rise(desk):
    future = desk.find("YIELD")
    desk.quote(future, 4.05, 4.05)
    desk.send("BUY", 5, future)
    desk.quote(future, 4.06, 4.06)
    p = desk.position(future)
    assert (p.unrealized, p.dv01) == (50, -50)  # $10 per bp per contract


def test_repo_interest_and_locked_in_rate(desk):
    symbol = "REPO GC 1M"
    i = desk.instruments[desk.symbol(symbol)]
    days = (i.end_date - i.start_date).days
    desk.quote(symbol, 3.60, 3.60)
    desk.send("BUY", 10_000_000, symbol)  # borrow cash
    fill = desk.engine.fills[0]
    assert fill.repo_interest == round(D(10_000_000) * D("0.036") * days / 360, 2)
    assert fill.end_date == i.end_date

    # Rates rise: having borrowed at the lower rate is a gain.
    desk.quote(symbol, 3.70, 3.70)
    gain = desk.position(symbol).unrealized
    assert gain == pytest.approx(D(10_000_000) * D("0.001") * days / 360)
    assert desk.position(symbol).dv01 * -10 == pytest.approx(gain)

    account = desk.engine.account(desk.engine.position_views())
    assert (account.repo_borrowed, account.gross_exposure) == (10_000_000, 0)


def test_fx_profit_is_converted_to_usd(desk):
    desk.quote("USD/JPY", 150, 150)
    desk.send("BUY", 1_000_000, "USD/JPY")
    desk.quote("USD/JPY", 151, 151)
    p = desk.position("USD/JPY")
    assert p.unrealized == pytest.approx(D(1_000_000) / 151)
    assert p.exposure == pytest.approx(1_000_000)


def test_execution_cost_in_usd(desk):
    desk.quote("USD/JPY", 149, 151)
    order = desk.send("SELL", 1000, "USD/JPY")
    assert order.cost_usd == round(D(1000) / 150, 2)


@pytest.mark.parametrize(
    ("args", "reason"),
    [
        (("BUY", 1500, "UST 10Y"), "Quantity must be a multiple of 1000"),
        (("BUY", 1, "AAPL", "LIMIT", {"limit_price": "99.001"}), "Price must be a multiple"),
        (("BUY", 1, "AAPL", "LIMIT", {"limit_yield": 4}), "Only bonds"),
        (("SELL", 1000, "UST 10Y", "STOP", {"stop_price": 90}), "Stop orders are not supported"),
        (("BUY", 1, "NOPE"), "Unknown symbol"),
    ],
)
def test_terms_are_checked_per_product(desk, args, reason):
    desk.quote("AAPL", 99, 100)
    desk.quote("UST 10Y", 99, 100)
    *plain, extra = args if isinstance(args[-1], dict) else (*args, {})
    order = desk.send(*plain, **extra)
    assert order.status == "REJECTED"
    assert order.reason.startswith(reason)
