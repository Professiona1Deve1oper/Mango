"""What happens to positions as the calendar moves on."""

from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from ems import dates
from ems.alerts import AlertRequest
from ems.app import Simulation
from ems.domain import OrderRequest
from ems.instruments import build_catalog
from ems.rfq import RfqRequest
from ems.store import Store
from tests.conftest import Desk


@pytest.fixture
def clock(monkeypatch):
    class Clock:
        def set(self, *ymd):
            monkeypatch.setattr(dates, "trade_date", lambda: date(*ymd))

    clock = Clock()
    clock.set(2026, 12, 14)
    return clock


@pytest.fixture
def desk(clock):
    return Desk()


def roll(desk):
    desk.engine.roll(build_catalog(dates.trade_date()))


def pnl(desk):
    """The result from positions alone, without interest on the cash balance."""
    engine = desk.engine
    return engine.account(engine.position_views()).net_pnl - engine.funds().interest


def test_day_orders_end_with_the_day(desk, clock):
    desk.quote("AAPL", 99, 100)
    today = desk.send("BUY", 10, "AAPL", "LIMIT", limit_price=90, time_in_force="DAY")
    stop = desk.send("BUY", 10, "AAPL", "STOP", stop_price=110, time_in_force="DAY")
    kept = desk.send("BUY", 10, "AAPL", "LIMIT", limit_price=90)
    roll(desk)  # a restart on the same day changes nothing
    assert today.status == "WORKING"
    clock.set(2026, 12, 15)
    roll(desk)
    assert [o.status for o in (today, stop, kept)] == ["CANCELED", "CANCELED", "WORKING"]
    assert today.reason == "The trading day ended"


@pytest.mark.parametrize(
    ("option", "side", "spot", "shares", "kind"),
    [
        ("230C", "BUY", 250, 100, "EXERCISE"),
        ("230C", "SELL", 250, -100, "ASSIGNMENT"),
        ("230P", "BUY", 200, -100, "EXERCISE"),
        ("230P", "SELL", 200, 100, "ASSIGNMENT"),
        ("230C", "BUY", 220, 0, "EXPIRY"),
    ],
)
def test_option_expiry(desk, clock, option, side, spot, shares, kind):
    symbol = next(s for s in desk.instruments if s.startswith("AAPL ") and s.endswith(option))
    desk.quote("AAPL", 230, 230)
    desk.quote(symbol, 6, 6)
    desk.send(side, 1, symbol)
    desk.quote("AAPL", spot, spot)

    clock.set(2027, 1, 15)
    roll(desk)
    assert desk.position(symbol).quantity != 0  # still trades on its last day

    clock.set(2027, 1, 19)
    roll(desk)
    assert desk.position(symbol).quantity == 0
    assert desk.engine.settlements[-1].kind == kind
    if shares:
        stock = desk.position("AAPL")
        assert (stock.quantity, stock.average_price) == (shares, 230)
    intrinsic = max(0, spot - 230 if option == "230C" else 230 - spot)
    assert pnl(desk) == (intrinsic - 6) * 100 * (1 if side == "BUY" else -1)


def test_future_settles_at_its_last_price(desk, clock):
    es = desk.symbol("ES")
    desk.quote(es, 6000, 6000)
    desk.send("BUY", 1, es)
    desk.quote(es, 6010, 6010)
    clock.set(2027, 3, 22)
    roll(desk)
    p = desk.position(es)
    assert (p.quantity, p.realized, p.mark) == (0, 500, None)


def test_bond_carry_accrues_daily_and_the_coupon_does_not_change_profit(desk, clock):
    bond = desk.symbol("UST 10Y")
    clock.set(2027, 5, 12)
    roll(desk)
    desk.quote(bond, 100, 100)
    desk.send("BUY", 1_000_000, bond)
    assert abs(pnl(desk)) < D("0.01")  # accrued interest paid is an asset, not a loss

    # May 15th is a Saturday, so this passes the coupon date.
    clock.set(2027, 5, 17)
    roll(desk)
    desk.quote(bond, 100, 100)
    (coupon,) = desk.engine.settlements
    assert (coupon.kind, coupon.interest) == ("COUPON", 20_000)  # 4% / 2 on $1M
    # Settlement moves from the 13th to the 18th: 5 days at about 4%.
    assert pnl(desk) == pytest.approx(D(1_000_000) * D("0.04") * 5 / 365, rel=D("0.02"))


def test_bond_is_repaid_at_maturity(desk, clock):
    bond = desk.symbol("UST 2Y")
    maturity = desk.instruments[bond].maturity
    clock.set(2028, 11, 1)
    roll(desk)
    desk.quote(bond, 99, 99)
    desk.send("SELL", 1000, bond)
    clock.set(maturity.year, maturity.month, maturity.day)
    roll(desk)
    p = desk.position(bond)
    assert (p.quantity, p.realized) == (0, -10)
    assert [s.kind for s in desk.engine.settlements] == ["COUPON", "MATURITY"]


def test_repo_accrues_then_ends_costing_exactly_its_interest(desk, clock):
    symbol = desk.symbol("REPO GC 1W")
    desk.quote(symbol, 3.6, 3.6)
    desk.send("BUY", 10_000_000, symbol)
    total = desk.engine.fills[0].repo_interest
    desk.quote(symbol, 3.8, 3.8)  # the market rate stops mattering by the end

    clock.set(2026, 12, 17)
    roll(desk)
    assert desk.position(symbol).carry == pytest.approx(-total * 3 / 7, abs=D("0.01"))
    assert desk.send("BUY", 1_000_000, symbol).reason == "This repo has already started"

    clock.set(2026, 12, 21)
    roll(desk)
    p = desk.position(symbol)
    assert (p.quantity, p.carry) == (0, -total)
    assert pnl(desk) == -total


def test_orders_on_ended_instruments_are_cancelled(desk, clock):
    repo, stock = desk.symbol("REPO GC O/N"), "AAPL"
    desk.quote(repo, 3.6, 3.7)
    desk.quote(stock, 99, 100)
    ended = desk.send("BUY", 1_000_000, repo, "LIMIT", limit_price="3.5")
    kept = desk.send("BUY", 1, stock, "LIMIT", limit_price=90)
    clock.set(2026, 12, 15)
    roll(desk)
    assert (ended.status, kept.status) == ("CANCELED", "WORKING")


def test_rolling_twice_or_restarting_pays_a_coupon_once(clock, tmp_path):
    desk = Desk(Store(tmp_path / "x.db"))
    bond = desk.symbol("UST 10Y")
    desk.quote(bond, 100, 100)
    desk.send("BUY", 1000, bond)
    clock.set(2027, 5, 17)
    roll(desk)
    roll(desk)
    desk.engine.store.close()
    again = Desk(Store(tmp_path / "x.db"))
    roll(again)
    assert len(again.engine.settlements) == 1
    assert again.engine.positions == desk.engine.positions


def test_a_year_of_holding_everything(clock):
    """Every product, rolled daily, with the simulated market running."""
    sim = Simulation(seed=3)
    for n, (symbol, i) in enumerate(sim.listed.items()):
        side = "BUY" if n % 2 else "SELL"
        sim.engine.submit(
            OrderRequest(client_order_id=str(n), symbol=symbol, side=side, type="MARKET",
                         quantity=i.lot)
        )  # fmt: skip
    day = date(2026, 12, 14)
    while day < date(2027, 12, 31):
        day += timedelta(days=1)
        if dates.is_trading_day(day):
            clock.set(day.year, day.month, day.day)
            sim.tick()
            sim.snapshot()
    held = {s for s, p in sim.engine.positions.items() if p.quantity}
    assert not any(sim.engine.instruments[s].expiry for s in held)
    assert set(sim.engine.quotes) == sim.engine.needs_quotes(sim.listed.keys())
    kinds = {s.kind for s in sim.engine.settlements}
    assert kinds >= {"COUPON", "REPO_END", "EXPIRY", "EXERCISE", "ASSIGNMENT"}


def test_daily_results_add_up_and_survive_a_restart(clock, tmp_path):
    sim = Simulation(seed=1, store=Store(tmp_path / "x.db"))
    sim.engine.submit(
        OrderRequest(client_order_id="a", symbol="AAPL", side="BUY", type="MARKET", quantity=100)
    )
    for day in (14, 15, 16):
        clock.set(2026, 12, day)
        for _ in range(20):
            sim.tick()
        sim.save_market()
    days = sim.snapshot().days
    assert [d.date.day for d in days] == [16, 15, 14]
    assert sum(d.net_pnl for d in days) == days[0].total == sim.snapshot().account.net_pnl
    assert (days[2].commission, days[0].commission) == (D("0.50"), 0)
    for d in days:
        assert d.net_pnl == d.price_gains + d.interest - d.commission
    sim.store.close()

    clock.set(2026, 12, 17)
    again = Simulation(seed=2, store=Store(tmp_path / "x.db"))
    assert again.snapshot().days[1:] == days


def test_alert_outlives_its_strike_leaving_the_list(clock, tmp_path):
    store = Store(tmp_path / "x.db")
    simulation = Simulation(1, store)
    symbol = next(s for s, i in simulation.listed.items() if i.strike == 220 and i.right == "C")
    engine = simulation.engine
    simulation.alerts.add(
        AlertRequest(symbol=symbol, price=60), engine.quotes, engine.instruments[symbol]
    )
    clock.set(2026, 12, 15)
    simulation.market._prices["AAPL"] = 290.0
    simulation.save_market()
    simulation.tick()
    assert symbol not in simulation.listed
    assert simulation.alerts.alerts[0].reached_at  # 70 in the money

    # Also when the server was off as the day changed.
    simulation.alerts.add(
        AlertRequest(symbol=symbol, price=1), engine.quotes, engine.instruments[symbol]
    )
    store.close()
    clock.set(2026, 12, 16)
    again = Simulation(1, Store(tmp_path / "x.db"))
    again.tick()
    assert symbol in again.engine.quotes
    assert len(again.alerts.alerts) == 2

    clock.set(2027, 2, 1)  # it expired in January, so this can never go off
    again.tick()
    assert [bool(a.reached_at) for a in again.alerts.alerts] == [True]
    again.tick()


def test_quote_request_open_as_the_day_changes(clock):
    simulation = Simulation(1)
    symbol = next(s for s in simulation.listed if s.startswith("REPO GC O/N"))
    rfq = simulation.rfqs.ask(RfqRequest(symbol=symbol, side="BUY", quantity=1_000_000))
    clock.set(2026, 12, 15)
    simulation.tick()
    assert rfq.status == "EXPIRED"
