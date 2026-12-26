from decimal import Decimal as D

import pytest

from ems.algos import AlgoManager, AlgoRequest
from ems.domain import now


def by_name(desk):
    return {g.name: g for g in desk.engine.costs()}


def test_nothing_before_the_first_fill(desk):
    assert desk.engine.costs() == []
    desk.quote("AAPL", 99, 101)
    desk.send("BUY", 10, "AAPL", "LIMIT", limit_price=90)
    assert desk.engine.costs() == []


def test_the_spread_is_a_cost_and_patience_saves_it(desk):
    desk.venues["EQUITY"]._commission = lambda quantity: quantity / 100
    desk.quote("AAPL", 99, 101)
    desk.send("BUY", 100, "AAPL")
    desk.send("BUY", 100, "AAPL", "LIMIT", limit_price=99)
    desk.quote("AAPL", 97, 98)
    found = by_name(desk)
    assert (found["Market orders"].slippage, found["Market orders"].traded) == (100, 10_100)
    assert found["Limit orders"].slippage < 0
    total = found["Total"]
    assert (total.orders, found["EQUITY"].orders) == (2, 2)
    assert total.slippage == found["Market orders"].slippage + found["Limit orders"].slippage
    assert total.fees == sum(f.commission for f in desk.engine.fills) == 2


def test_every_product_in_dollars(desk):
    desk.quote("USD/JPY", 99, 101)
    desk.send("BUY", 1000, "USD/JPY")
    es = desk.symbol("ES")
    desk.quote(es, 5999, 6001)
    desk.send("SELL", 2, es)
    repo = desk.find("REPO")
    desk.quote(repo, 4, 5)
    desk.send("BUY", 10_000_000, repo)
    found = by_name(desk)
    assert found["FX"].traded == pytest.approx(1010)
    assert found["FX"].slippage == 10  # 1,000 yen
    assert (found["FUTURE"].traded, found["FUTURE"].slippage) == (2 * 50 * 5999, 100)
    assert found["REPO"].traded == 10_000_000


def test_pieces_sent_by_an_algorithm(desk):
    desk.quote("AAPL", 99, 101)
    algos = AlgoManager(desk.engine)
    algos.start(AlgoRequest(client_order_id="a", strategy="TWAP", symbol="AAPL", side="BUY",
                            quantity=D(100), minutes=1, slices=2))  # fmt: skip
    algos.tick(now())
    found = by_name(desk)
    assert found["By an algorithm"].orders >= 1 and "Market orders" not in found
