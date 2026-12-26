from datetime import date
from decimal import Decimal as D

import pytest

from ems import dates
from ems.engine import STARTING_CASH
from ems.instruments import build_catalog
from ems.positions import cash_moved
from ems.store import Store
from tests.conftest import Desk

A_NIGHT = D("833.33")  # 3% on $10 million


@pytest.fixture
def clock(monkeypatch):
    class Clock:
        def set(self, day, *desks):
            monkeypatch.setattr(dates, "trade_date", lambda: date(2026, 12, day))
            for desk in desks:
                desk.engine.roll(build_catalog(dates.trade_date()))

    clock = Clock()
    clock.set(14)  # a Monday
    return clock


@pytest.fixture
def desk(clock):
    return Desk()


def earned(desk):
    return [(i.amount, i.nights) for i in desk.engine.cash_interest]


def test_cash_earns_every_night_including_weekends(desk, clock):
    assert desk.engine.funds().next_interest == A_NIGHT
    clock.set(15, desk)
    assert earned(desk) == [(A_NIGHT, 1)]
    clock.set(15, desk)  # nothing more for the same day
    clock.set(18, desk)
    assert desk.engine.funds().next_interest == pytest.approx(3 * A_NIGHT, abs=1)
    clock.set(21, desk)
    assert [nights for _, nights in earned(desk)] == [1, 3, 3]
    funds = desk.engine.funds()
    assert funds.cash == STARTING_CASH + funds.interest
    assert funds.interest == sum(amount for amount, _ in earned(desk))
    assert desk.engine.account([]).net_pnl == funds.interest


def fees(desk):
    return [
        (s.symbol, s.interest, s.trade_date.day)
        for s in desk.engine.settlements if s.kind == "SHORT_FEE"
    ]  # fmt: skip


def test_short_stock_pays_to_borrow_it(desk, clock):
    desk.quote("AAPL", 240, 240)
    desk.quote("SPY", 600, 600)
    desk.send("SELL", 1_000, "AAPL")
    desk.send("BUY", 1_000, "SPY")
    clock.set(15, desk)
    clock.set(15, desk)
    assert fees(desk) == [("AAPL", D("-2.00"), 15)]  # 0.3% a year on $240,000
    clock.set(18, desk)
    desk.quote("AAPL", 480, 480)
    clock.set(21, desk)  # over a weekend, at the new price
    assert fees(desk)[1:] == [("AAPL", D("-6.00"), 18), ("AAPL", D("-12.00"), 21)]
    aapl = desk.engine.positions["AAPL"]
    assert aapl.carry() == -20
    pnl = desk.engine.account(desk.engine.position_views()).net_pnl
    assert desk.engine.funds().equity == STARTING_CASH + pnl
    desk.send("BUY", 1_000, "AAPL")
    assert desk.engine.closed_trades()[-1].pnl == -240_000 - 20 - aapl.commission
    clock.set(22, desk)
    assert len(fees(desk)) == 3


def test_no_fee_before_an_option_opened_the_short(monkeypatch):
    monkeypatch.setattr(dates, "trade_date", lambda: date(2026, 12, 14))
    desk = Desk()
    desk.quote("AAPL", 240, 240)
    desk.quote("AAPL 270115 230C", 10, 10)
    desk.send("SELL", 1, "AAPL 270115 230C")
    monkeypatch.setattr(dates, "trade_date", lambda: date(2027, 1, 19))
    desk.engine.roll(build_catalog(dates.trade_date()))
    assert desk.engine.positions["AAPL"].quantity == -100
    assert fees(desk) == []


def test_borrowing_from_the_broker_costs_more(desk, clock):
    desk.quote("UST 10Y", 100, 100)
    desk.send("BUY", 20_000_000, "UST 10Y")
    accrued = desk.engine.fills[-1].accrued_interest
    clock.set(15, desk)
    # Bought on Monday, paid for on Tuesday: Monday night still earns on it all.
    assert earned(desk) == [(A_NIGHT, 1)]
    clock.set(16, desk)
    owed = 10_000_000 + accrued - A_NIGHT
    assert desk.engine.cash_interest[-1].balance == -owed
    assert earned(desk)[-1] == (-round(owed * D("0.055") / 360, 2), 1)


def test_repo_cash_counts_at_once_and_is_cheaper_than_the_broker(desk, clock):
    desk.quote("UST 10Y", 100, 100)
    desk.quote("REPO GC 1W", "3.60", "3.60")
    desk.send("BUY", 20_000_000, "UST 10Y")
    desk.send("BUY", 11_000_000, "REPO GC 1W")
    clock.set(15, desk)
    assert earned(desk) == [(D(1_750), 1)]  # on 21 million
    clock.set(16, desk)
    assert earned(desk)[-1][0] > 0  # nothing left to borrow from the broker
    repo_a_night = 11_000_000 * D("0.036") / 360
    broker_a_night = 11_000_000 * D("0.055") / 360
    assert repo_a_night < broker_a_night


@pytest.mark.parametrize("prefix", ["REPO GC O/N", "REPO GC 1W"])
def test_days_with_the_server_off_come_to_the_same(clock, prefix):
    results = []
    for days in ((15, 16, 17, 18, 21, 22, 23, 24), (24,)):
        clock.set(14)
        desk = Desk()
        desk.quote(prefix, "3.60", "3.60")
        desk.send("BUY", 50_000_000, prefix)
        for day in days:
            clock.set(day, desk)
        results.append(desk.engine.funds())
    every_day, all_at_once = results
    assert every_day.interest > 5_000
    # Only interest on interest is missed. Being a night out would be $833 or more.
    assert 0 < every_day.cash - all_at_once.cash < 20


def test_every_payment_adds_up_to_the_cash_balance(desk, clock):
    for symbol, price in (
        ("AAPL", 230), ("AAPL 270115 230C", 8), ("UST 10Y", 100), ("REPO GC O/N", "3.6"),
    ):  # fmt: skip
        desk.quote(symbol, price, price)
    for side, quantity, symbol in (
        ("BUY", 300, "AAPL"), ("SELL", 500, "AAPL"), ("SELL", 2, "AAPL 270115 230C"),
        ("BUY", 3_000_000, "UST 10Y"), ("SELL", 1_000_000, "UST 10Y"),
        ("BUY", 2_000_000, "REPO GC O/N"),
    ):  # fmt: skip
        assert desk.send(side, quantity, symbol).status == "FILLED"
    clock.set(17, desk)
    engine = desk.engine
    assert engine.settlements
    moved = sum(
        cash_moved(engine.instruments[e.symbol], e) for e in (*engine.fills, *engine.settlements)
    )
    funds = engine.funds()
    assert funds.cash == pytest.approx(STARTING_CASH + funds.interest + moved)


def test_interest_survives_a_restart_and_is_not_added_twice(clock, tmp_path):
    path = tmp_path / "x.db"
    desk = Desk(Store(path))
    desk.engine.roll({})
    clock.set(15, desk)
    desk.engine.store.close()
    again = Desk(Store(path))
    clock.set(15, again)
    assert earned(again) == [(A_NIGHT, 1)]


def test_a_database_from_before_cash_was_tracked_does_not_start_in_debt(clock, tmp_path):
    path = tmp_path / "x.db"
    desk = Desk(Store(path))
    desk.quote("AAPL", 100, 100)
    desk.send("BUY", 10_000, "AAPL")
    desk.engine.roll({})
    desk.engine.store._db.execute("DELETE FROM ledger WHERE kind = 'transfer'")
    desk.engine.store.close()
    clock.set(16)
    again = Desk(Store(path))
    again.quote("AAPL", 100, 100)
    clock.set(16, again)
    # One night on 10 million, then one with the million for the shares gone.
    assert earned(again) == [(D("1583.33"), 2)]
