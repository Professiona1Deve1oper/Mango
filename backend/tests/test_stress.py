from decimal import Decimal as D

import pytest

from ems.app import Simulation
from ems.domain import OrderRequest
from ems.stress import SCENARIOS, Shock


def total(desk, **shock):
    return desk.engine.stress("x", Shock(**shock)).total


def test_no_shock_changes_nothing():
    sim = Simulation(seed=1)
    for n, (symbol, i) in enumerate(sim.listed.items()):
        sim.engine.submit(OrderRequest(client_order_id=str(n), symbol=symbol, side="BUY",
                                       type="MARKET", quantity=i.lot))  # fmt: skip
    result = sim.engine.stress("x", Shock())
    assert len(result.by_asset) == 7
    assert abs(result.total) < D("0.01")
    for name, shock in SCENARIOS.items():
        assert sim.engine.stress(name, shock).total != 0


def test_straight_line_products(desk):
    desk.quote("AAPL", 200, 200)
    desk.send("BUY", 10, "AAPL")
    assert total(desk, stocks_pct=-10) == pytest.approx(-200)
    es = desk.symbol("ES")
    desk.quote(es, 6000, 6000)
    desk.send("SELL", 1, es)
    assert total(desk, stocks_pct=-10) == pytest.approx(-200 + 30_000)
    assert total(desk, crude_pct=-10) == pytest.approx(0)


def test_rates_products(desk):
    zn, y10 = desk.symbol("ZN"), desk.symbol("10Y")
    desk.quote(zn, 112, 112)
    desk.quote(y10, 4, 4)
    desk.send("BUY", 1, zn)
    assert total(desk, yields_bp=10) == pytest.approx(-650)
    desk.send("BUY", 1, y10)
    assert total(desk, yields_bp=10) == pytest.approx(-550)


def test_bond_gains_more_than_it_loses(desk):
    desk.quote("UST 30Y", 100, 100)
    desk.send("BUY", 1_000_000, "UST 30Y")
    assert total(desk, yields_bp=-100) > -total(desk, yields_bp=100) > 0


def test_long_straddle_gains_either_way_and_from_volatility(desk):
    desk.quote("AAPL", 230, 230)
    for right in "CP":
        symbol = next(s for s in desk.instruments if s.startswith("AAPL ") and s.endswith(f"230{right}"))
        desk.quote(symbol, 6, 6)
        desk.send("BUY", 1, symbol)
    assert total(desk, stocks_pct=20) > 0
    assert total(desk, stocks_pct=-20) > 0
    assert total(desk, volatility_points=5) > 0


def test_fx_in_dollars(desk):
    desk.quote("EUR/USD", "1.10", "1.10")
    desk.quote("USD/JPY", 150, 150)
    desk.send("BUY", 100_000, "EUR/USD")
    assert total(desk, dollar_pct=10) == pytest.approx(-10_000)
    desk.send("BUY", 100_000, "USD/JPY")
    assert total(desk, dollar_pct=10) == pytest.approx(D(-10_000) + D(100_000) * 15 / 165)


def test_yields_that_move_apart():
    shock = Shock(yields_bp=10, steepen_bp=100)
    assert [shock.yield_move(years) for years in (0.1, 2, 6, 10, 30)] == [-40, -40, 10, 60, 60]


def test_a_steeper_curve_pays_those_long_the_short_end(desk):
    for symbol in ("UST 2Y", "UST 30Y"):
        desk.quote(symbol, 100, 100)
    desk.send("BUY", 1_000_000, "UST 2Y")
    short_end = total(desk, steepen_bp=100)
    assert short_end == pytest.approx(total(desk, yields_bp=-50), rel=D("0.02")) and short_end > 0
    desk.send("SELL", 100_000, "UST 30Y")
    assert total(desk, steepen_bp=100) > short_end
    assert total(desk, steepen_bp=-100) < 0


def test_yield_futures_count_as_ten_years(desk):
    y10 = desk.symbol("10Y")
    desk.quote(y10, 4, 4)
    desk.send("BUY", 1, y10)
    assert total(desk, steepen_bp=100) == pytest.approx(500)
