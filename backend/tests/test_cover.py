"""A sold option needs less margin when something else held limits its loss."""

from datetime import date
from decimal import Decimal as D

import pytest

from ems import dates
from ems.algos import AlgoManager
from ems.domain import AssetClass
from tests.conftest import Desk

JAN, FEB = "270115", "270219"
NAKED = 4_600  # 20% of 230, for 100 shares


@pytest.fixture
def desk(monkeypatch):
    monkeypatch.setattr(dates, "trade_date", lambda: date(2026, 12, 14))
    desk = Desk()
    desk.quote("AAPL", 230, 230)
    desk.quote("SPY", 600, 600)
    for expiry in (JAN, FEB):
        for strike, call, put in ((220, 13, 3), (225, 10, 4), (230, 7, 7), (235, 4, 10)):
            desk.quote(f"AAPL {expiry} {strike}C", call, call)
            desk.quote(f"AAPL {expiry} {strike}P", put, put)
    return desk


def trade(desk, *trades):
    for quantity, name in trades:
        symbol = f"AAPL {name}" if " " in name else name
        order = desk.send("BUY" if quantity > 0 else "SELL", abs(quantity), symbol)
        assert order.status == "FILLED", order.reason


def tied_up(desk):
    """Margin for options, without what the bought ones cost."""
    options = desk.engine.funds().by_asset[AssetClass.OPTION]
    assert options.initial == options.maintenance
    bought = sum(
        p.quantity * 100 * desk.engine.quotes[s].mid
        for s, p in desk.engine.positions.items() if p.quantity > 0 and " " in s
    )  # fmt: skip
    return options.initial - bought


@pytest.mark.parametrize(
    ("trades", "expected"),
    [
        ([(-1, f"{JAN} 230C")], NAKED),
        # The gap of 5, less the 7 or 4 it already counts as owing.
        ([(1, f"{JAN} 235C"), (-1, f"{JAN} 230C")], 0),
        ([(1, f"{JAN} 230P"), (-1, f"{JAN} 235P")], 0),
        ([(1, f"{JAN} 220P"), (-1, f"{JAN} 230P")], 300),
        # Bought at the better strike, so there is nothing to lose.
        ([(1, f"{JAN} 225C"), (-1, f"{JAN} 230C")], 0),
        # Only as many as there are.
        ([(1, f"{JAN} 225C"), (-3, f"{JAN} 230C")], 2 * NAKED),
        # A longer option covers, a shorter one does not.
        ([(1, f"{FEB} 230C"), (-1, f"{JAN} 230C")], 0),
        ([(1, f"{JAN} 230C"), (-1, f"{FEB} 230C")], NAKED),
        # Nor does the other kind, or the wrong direction in the stock.
        ([(1, f"{JAN} 230P"), (-1, f"{JAN} 230C")], NAKED),
        ([(100, "AAPL"), (-1, f"{JAN} 230P")], NAKED),
        ([(100, "SPY"), (-1, f"{JAN} 230C")], NAKED),
        # Covered by shares, a hundred at a time.
        ([(100, "AAPL"), (-1, f"{JAN} 230C")], 0),
        ([(199, "AAPL"), (-2, f"{JAN} 230C")], NAKED),
        ([(-100, "AAPL"), (-1, f"{JAN} 230P")], 0),
    ],
)
def test_cover(desk, trades, expected):
    trade(desk, *trades)
    assert tied_up(desk) == expected


def test_only_one_half_of_a_condor_can_lose(desk):
    trade(desk, (1, f"{JAN} 220P"), (1, f"{JAN} 235C"), (-1, f"{JAN} 225P"), (-1, f"{JAN} 230C"))
    # Either half loses up to 500, less the 4 + 7 that both sold ones already count as owing.
    assert tied_up(desk) == 0
    trade(desk, (-1, f"{JAN} 235C"), (-1, f"{JAN} 225P"), (1, f"{JAN} 230P"))
    # Now one call is without cover, so nothing limits the loss.
    assert tied_up(desk) > 1_000


def test_halves_that_owe_little(desk):
    for strike, right in ((220, "P"), (225, "P"), (230, "C"), (235, "C")):
        desk.quote(f"AAPL {JAN} {strike}{right}", 1, 1)
    trade(desk, (1, f"{JAN} 220P"), (1, f"{JAN} 235C"), (-1, f"{JAN} 225P"), (-1, f"{JAN} 230C"))
    assert tied_up(desk) == 300  # 500 for one half, less 1 + 1 owing; 800 in pairs


def test_an_option_does_not_cover_twice_across_expiries(desk):
    trade(desk, (1, f"{FEB} 235C"), (-1, f"{JAN} 230C"), (-1, f"{FEB} 235P"), (1, f"{FEB} 220P"))
    # The February call covers January, so February is taken in pairs: 1,500 less the 1,000 owing.
    assert tied_up(desk) == 500


def test_one_cover_is_used_once(desk):
    trade(desk, (1, f"{JAN} 220P"), (-1, f"{JAN} 230P"), (-1, f"{JAN} 225P"))
    # It saves 4,300 on the 230 put (4,600 to 300), and 4,000 on the other.
    assert tied_up(desk) == 300 + 4_100


def test_cover_that_may_be_sold_does_not_count(desk):
    trade(desk, (1, f"{JAN} 235C"), (-1, f"{JAN} 230C"))
    order = desk.send("SELL", 1, f"AAPL {JAN} 235C", "LIMIT", limit_price=9)
    funds = desk.engine.funds().by_asset[AssetClass.OPTION]
    assert (funds.initial, funds.maintenance) == (400 + NAKED, 400)
    desk.engine.cancel(order.id)
    assert tied_up(desk) == 0


def test_a_small_account_can_trade_spreads_but_not_uncover_them(desk):
    desk.engine.transfer(D(2_000) - desk.engine.funds().cash)
    assert "of margin" in desk.send("SELL", 1, f"AAPL {JAN} 230C").reason
    trade(desk, (1, f"{JAN} 235C"), (-1, f"{JAN} 230C"))
    assert "of margin" in desk.send("SELL", 1, f"AAPL {JAN} 235C").reason
    # Closing everything buys back the sold one first.
    assert AlgoManager(desk.engine).close_all() == []
    assert not any(p.quantity for p in desk.engine.positions.values())


def test_margin_change_agrees_with_what_happens(desk):
    legs = [(1, f"AAPL {JAN} 220P"), (-1, f"AAPL {JAN} 230P")]
    before = desk.engine.funds().initial
    change = desk.engine.margin_change([(s, D(q)) for q, s in legs])
    for q, s in legs:
        desk.send("BUY" if q > 0 else "SELL", 1, s)
    assert desk.engine.funds().initial - before == change == 300 + 300
