"""Random trading across every product, with new days and restarts, to find
combinations nobody thought to test. The books must agree throughout."""

import random
from datetime import date

import pytest

from ems import dates
from ems.algos import AlgoRefused, AlgoRequest
from ems.app import Simulation, snapshot_json
from ems.domain import AmendRequest, OrderRequest
from ems.engine import AmendRefused, SpreadRefused
from ems.rfq import RfqRefused, RfqRequest
from ems.store import Store

STEPS = 150


def act(simulation, choose, step):
    engine = simulation.engine
    symbol = choose.choice(list(simulation.listed))
    i, quote = engine.instruments[symbol], engine.quotes[symbol]
    side = choose.choice(["BUY", "SELL"])
    quantity = i.lot * choose.randint(1, 50)
    order = {
        "client_order_id": str(step), "symbol": symbol, "side": side, "quantity": quantity,
    }
    near = max(quote.bid + choose.randint(-20, 20) * i.tick, i.tick)
    match choose.randint(1, 11):
        case 1 | 2 | 3:
            engine.submit(OrderRequest(type="MARKET", **order))
        case 4 | 5:
            engine.submit(OrderRequest(type="LIMIT", limit_price=near, **order))
        case 6 if i.asset_class not in ("BOND", "REPO"):
            engine.submit(OrderRequest(type="STOP", stop_price=near, **order))
        case 7:
            simulation.algos.start(
                AlgoRequest(
                    strategy="ICEBERG", limit_price=near, display_quantity=i.lot, **order
                )
            )
        case 8 if working := engine.open_orders():
            picked = choose.choice(working)
            engine.amend(picked.id, AmendRequest(quantity=picked.quantity + i.lot))
        case 9 if working := engine.open_orders():
            engine.cancel(choose.choice(working).id)
        case 11:
            options = [s for s in simulation.listed if engine.instruments[s].underlying]
            sides = zip(choose.sample(options, 2), choose.choices(["BUY", "SELL"], k=2), strict=True)
            sent = engine.submit_together([
                OrderRequest(client_order_id=f"{step}-{s}", symbol=s, side=way, type="MARKET",
                             quantity=choose.randint(1, 30))
                for s, way in sides
            ])  # fmt: skip
            assert [o.status for o in sent] == ["FILLED", "FILLED"]
        case 10:
            simulation.rfqs.ask(RfqRequest(symbol=symbol, side=side, quantity=quantity))


def books(simulation):
    return {
        s: (p.quantity, p.average_price, p.realized, p.interest, p.commission)
        for s, p in simulation.engine.positions.items()
    }


@pytest.mark.parametrize("seed", [1, 2])
def test_random_trading(seed, tmp_path, monkeypatch):
    today = date(2026, 12, 14)
    monkeypatch.setattr(dates, "trade_date", lambda: today)
    choose = random.Random(seed)
    simulation = Simulation(seed, Store(tmp_path / "x.db"))
    for step in range(STEPS):
        try:
            act(simulation, choose, step)
        except (AlgoRefused, AmendRefused, RfqRefused, SpreadRefused):
            pass  # a clear refusal is a fine answer
        simulation.tick()

        if step % 15 == 14:
            today = dates.add_trading_days(today, choose.choice([1, 1, 5]))
            simulation.tick()
        if step % 40 == 39:
            before = books(simulation)
            simulation.save_market()
            simulation.store.close()
            simulation = Simulation(seed, Store(tmp_path / "x.db"))
            assert books(simulation) == before

        snapshot = simulation.snapshot()
        snapshot_json.dump_json(snapshot)  # what the screen is sent
        funds = snapshot.funds
        assert funds.equity == pytest.approx(funds.paid_in + snapshot.account.net_pnl)
        orders = simulation.engine.orders.values()
        assert all(0 <= o.filled_quantity <= o.quantity for o in orders)
        working = {o.id for o in simulation.engine.open_orders()}
        assert working == {o.id for o in orders if o.status.is_open}
    assert len(simulation.engine.positions) > 10
