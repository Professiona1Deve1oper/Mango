from datetime import timedelta
from decimal import Decimal as D

import pytest

from ems.domain import now
from ems.rfq import RfqDesk, RfqRefused, RfqRequest


@pytest.fixture
def rfqs(desk):
    desk.quote("UST 10Y", 100, "100.015625")
    desk.quote("REPO GC O/N", "3.60", "3.62")
    desk.quote("AAPL", 99, 100)
    return RfqDesk(desk.engine, seed=1)


def ask(desk, rfqs, start, side="BUY", quantity=5_000_000, symbol="UST 10Y"):
    return rfqs.ask(RfqRequest(symbol=desk.symbol(symbol), side=side, quantity=quantity), start)


def test_dealers_answer_over_time_and_the_best_is_first(desk, rfqs):
    start = now()
    for side, sign in (("BUY", 1), ("SELL", -1)):
        rfq = ask(desk, rfqs, start, side)
        rfqs.tick(start)
        assert rfq.quotes == []
        rfqs.tick(start + timedelta(seconds=4))
        prices = [q.price * sign for q in rfq.quotes]
        assert len(prices) >= 2
        assert prices == sorted(prices)
        assert all(p % D("0.015625") == 0 for p in prices)
        assert all((p * sign - D("100.0078125")) * sign > 0 for p in prices)  # their margin


def test_accepting_fills_in_full_at_the_quoted_price(desk, rfqs):
    start = now()
    rfq = ask(desk, rfqs, start)
    rfqs.tick(start + timedelta(seconds=4))
    best = rfq.quotes[0]
    order = rfqs.accept(rfq.id, best.dealer, start + timedelta(seconds=5))
    assert (order.status, order.average_price, order.venue) == ("FILLED", best.price, "SIM-DEALERS")
    assert desk.position("UST 10Y").quantity == 5_000_000
    with pytest.raises(RfqRefused, match="already traded"):
        rfqs.accept(rfq.id, best.dealer, start + timedelta(seconds=5))


def test_old_quotes_cannot_be_traded(desk, rfqs):
    start = now()
    rfq = ask(desk, rfqs, start)
    rfqs.tick(start + timedelta(seconds=4))
    dealer = rfq.quotes[0].dealer
    with pytest.raises(RfqRefused, match="expired"):
        rfqs.accept(rfq.id, dealer, start + timedelta(seconds=14))
    rfqs.tick(start + timedelta(seconds=20))
    assert (rfq.status, rfq.quotes) == ("EXPIRED", [])


def test_risk_is_checked_when_asking_and_again_when_trading(desk, rfqs):
    start = now()
    with pytest.raises(RfqRefused, match="over the"):
        ask(desk, rfqs, start, quantity=50_000_000)
    with pytest.raises(RfqRefused, match="only quote bonds and repo"):
        ask(desk, rfqs, start, quantity=1, symbol="AAPL")
    rfq = ask(desk, rfqs, start, symbol="REPO GC O/N")
    rfqs.tick(start + timedelta(seconds=4))
    desk.engine.set_kill_switch(True)
    order = rfqs.accept(rfq.id, rfq.quotes[0].dealer, start + timedelta(seconds=5))
    assert (order.status, rfq.status) == ("REJECTED", "REJECTED")


def test_a_trade_cut_off_by_a_crash_is_cancelled(desk, rfqs):
    start = now()
    rfq = ask(desk, rfqs, start)
    rfqs.tick(start + timedelta(seconds=4))
    rfqs._venue.submit = lambda order: None  # the answer never came
    order = rfqs.accept(rfq.id, rfq.quotes[0].dealer, start + timedelta(seconds=5))
    assert order.status.is_open
    desk.engine.resume()
    assert (order.status, desk.engine.open_orders()) == ("CANCELED", [])
