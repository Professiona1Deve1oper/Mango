from datetime import date
from decimal import Decimal as D

import pytest

from ems import dates
from ems.instruments import build_catalog
from tests.conftest import Desk


@pytest.fixture
def desk(monkeypatch):
    monkeypatch.setattr(dates, "trade_date", lambda: date(2026, 12, 14))
    return Desk()


def coming(desk):
    return [(str(u.kind), u.date, u.cash) for u in desk.engine.upcoming()]


def test_nothing_held(desk):
    assert coming(desk) == []


@pytest.mark.parametrize(
    ("option", "side", "kind", "cash", "text"),
    [
        ("230C", "BUY", "EXERCISE", -23_000, "you buy 100 AAPL at 230"),
        ("230C", "SELL", "ASSIGNMENT", 23_000, "you sell 100 AAPL at 230"),
        ("240P", "BUY", "EXERCISE", 24_000, "you sell 100 AAPL at 240"),
        ("240P", "SELL", "ASSIGNMENT", -24_000, "you buy 100 AAPL at 240"),
        ("240C", "BUY", "EXPIRY", None, "Worthless"),
    ],
)
def test_options(desk, option, side, kind, cash, text):
    desk.quote("AAPL", 235, 235)
    symbol = f"AAPL 270115 {option}"
    desk.quote(symbol, 8, 8)
    desk.send(side, 1, symbol)
    assert coming(desk) == [(kind, date(2027, 1, 15), cash)]
    assert text in desk.engine.upcoming()[0].text


def test_it_says_what_then_happens(desk, monkeypatch):
    """Whatever is promised for a repo and a bond is what the roll later books."""
    repo, bond = desk.symbol("REPO GC 1W"), desk.symbol("UST 2Y")
    desk.quote(repo, "3.60", "3.60")
    desk.quote(bond, 100, 100)
    desk.send("BUY", 10_000_000, repo)
    desk.send("BUY", 1_000_000, bond)
    soon = {u.kind: u for u in desk.engine.upcoming()}
    assert soon["REPO_END"].cash == -10_000_000 - D("7000.00")  # 7 days at 3.60%
    monkeypatch.setattr(dates, "trade_date", lambda: date(2027, 6, 14))
    desk.engine.roll(build_catalog(dates.trade_date()))
    booked = {s.kind: s for s in desk.engine.settlements}
    assert booked["REPO_END"].interest == -7_000
    assert booked["COUPON"].interest == soon["COUPON"].cash
    assert soon["COUPON"].date <= booked["COUPON"].settle_date
    # The next coupon now, not the one already paid.
    assert next(u for u in desk.engine.upcoming() if u.kind == "COUPON").date > date(2027, 6, 14)


def test_soonest_first(desk):
    for symbol, price in (("ES", 6000), ("REPO GC 1W", "3.6"), ("UST 10Y", 100)):
        desk.quote(symbol, price, price)
        desk.send("BUY", desk.instruments[desk.symbol(symbol)].lot, symbol)
    found = [u.date for u in desk.engine.upcoming()]
    assert found == sorted(found) and len(found) == 4
