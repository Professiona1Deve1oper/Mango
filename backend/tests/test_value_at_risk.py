import math

import pytest

from ems import value_at_risk
from ems.domain import AssetClass

DAILY = 1 / math.sqrt(252)


def var(desk):
    return desk.engine.value_at_risk()


@pytest.fixture
def desk(desk):
    desk.quote("AAPL", 230, 230)
    desk.quote("SPY", 600, 600)
    desk.quote("ES", 6000, 6000)
    desk.quote("UST 10Y", 100, 100)
    desk.quote("USD/JPY", 150, 150)
    return desk


def option(desk, right, strike=230):
    return next(s for s in desk.instruments if s.startswith("AAPL ") and s.endswith(f" {strike}{right}"))


def test_nothing_held_nothing_at_risk(desk):
    assert (var(desk).loss_95, var(desk).loss_99, var(desk).by_asset) == (0, 0, {})


@pytest.mark.parametrize("side", ["BUY", "SELL"])
def test_one_stock_matches_the_formula(desk, side):
    desk.send(side, 1000, "AAPL")
    result, daily = var(desk), 230_000 * 0.27 * DAILY
    assert float(result.loss_95) == pytest.approx(1.645 * daily, rel=0.05)
    assert float(result.loss_99) == pytest.approx(2.326 * daily, rel=0.07)
    assert float(result.worst_days) == pytest.approx(2.665 * daily, rel=0.07)


def test_a_future_hedges_what_it_follows(desk):
    desk.send("BUY", 500, "SPY")
    alone = var(desk).loss_95
    desk.send("SELL", 1, "ES")
    hedged = var(desk)
    assert hedged.loss_95 < alone / 100
    assert hedged.by_asset[AssetClass.EQUITY] == alone  # each product on its own


def test_different_things_partly_cancel(desk):
    desk.send("BUY", 1000, "AAPL")
    desk.send("BUY", 2_000_000, "UST 10Y")
    desk.send("BUY", 1_000_000, "USD/JPY")
    result = var(desk)
    assert max(result.by_asset.values()) < result.loss_95 < sum(result.by_asset.values())


def test_a_bought_option_cannot_lose_more_than_it_cost(desk):
    call = option(desk, "C")
    desk.quote(call, 7, 7)
    desk.send("BUY", 10, call)
    bought = var(desk)
    assert 0 < bought.loss_95 < bought.loss_99 < 7_000
    desk.send("SELL", 20, call)
    assert var(desk).loss_99 > bought.loss_99  # losses on a sold one grow faster


def test_it_only_moves_when_the_book_does(desk):
    desk.send("BUY", 100, "AAPL")
    first = var(desk)
    value_at_risk._draws.cache_clear()
    assert var(desk) == first
