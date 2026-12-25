import asyncio
import dataclasses
import random
from datetime import timedelta
from decimal import Decimal as D
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from ems import alpaca
from ems.algos import AlgoRequest
from ems.alpaca import client as http
from ems.alpaca import venue
from ems.alpaca.symbols import to_alpaca
from ems.app import Simulation, WrongDatabase, create_app
from ems.domain import AmendRequest, OrderRequest
from ems.engine import AmendRefused
from ems.store import Store
from tests.fake_alpaca import FakeAlpaca


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(venue, "RETRY_SECONDS", 0)
    monkeypatch.setattr(venue, "DOUBT_SECONDS", 0.02)
    monkeypatch.setattr(venue, "CANCEL_PATIENCE", 0.02)
    monkeypatch.setattr(venue, "OPTION_IOC_SECONDS", 0)
    monkeypatch.setattr(http, "BUSY_WAIT", 0)
    monkeypatch.setattr(http, "REQUESTS_PER_MINUTE", 1_000_000)
    monkeypatch.setattr(http, "ROUTINE_PER_MINUTE", 1_000_000)


class Paper:
    """Mango connected to a stand-in for Alpaca, stepped by hand."""

    def __init__(self, fake=None, store=None):
        self.fake = fake or FakeAlpaca()
        self.broker = alpaca.AlpacaPaper("key", "secret", self.fake)
        self.sim = Simulation(seed=1, store=store, broker=self.broker)
        self.engine = self.sim.engine

    async def start(self):
        self.broker.venue.start()
        for _ in range(3):  # stocks are priced, options listed around them, then priced
            await self.step()
        return self

    async def step(self):
        await self.broker.poll_quotes()
        self.sim.tick()
        await self.broker.venue.settle()
        await self.broker.venue.poll()

    def send(self, side, quantity, symbol="AAPL", type="MARKET", **extra):
        return self.engine.submit(OrderRequest(
            client_order_id=uuid4().hex, symbol=symbol, side=side, type=type,
            quantity=quantity, **extra,
        ))  # fmt: skip

    def option(self, right="C"):
        return next(s for s, i in self.sim.listed.items() if i.right == right)

    def held(self, symbol="AAPL"):
        p = self.engine.positions.get(symbol)
        return p.quantity if p else 0


def run(test):
    """Let a test be a coroutine."""
    def wrapper():
        asyncio.run(asyncio.wait_for(test(), 20))
    wrapper.__name__ = test.__name__
    return wrapper


def test_option_symbols():
    assert to_alpaca("AAPL 261218 230C") == "AAPL261218C00230000"
    assert to_alpaca("SPY 270115 87.5P") == "SPY270115P00087500"
    assert to_alpaca("AAPL") == "AAPL"


@run
async def test_a_stock_order_fills_at_the_real_price():
    p = await Paper().start()
    order = p.send("BUY", 100)
    assert order.status == "PENDING_NEW"  # nothing is assumed before Alpaca answers
    await p.step()
    assert (order.status, order.average_price) == ("FILLED", D("270.12"))
    assert (order.venue, p.held()) == ("ALPACA-PAPER", 100)
    assert p.fake.last["client_order_id"].endswith("-O000001-1")
    assert [e.text for e in order.events] == [
        "Received", "Accepted by ALPACA-PAPER", "Filled 100 at 270.12"
    ]  # fmt: skip


@run
async def test_alpaca_ends_day_orders_itself():
    p = await Paper(FakeAlpaca(fills=False)).start()
    order = p.send("BUY", 1, type="LIMIT", limit_price="1.00", time_in_force="DAY")
    await p.step()
    assert p.fake.last["time_in_force"] == "day"
    p.engine.date -= timedelta(1)
    p.engine.roll(p.sim.listed)
    await p.step()
    assert order.status == "WORKING"  # placed after the close, it is for the next day


@run
async def test_one_missing_price_does_not_hold_up_other_options():
    fake = FakeAlpaca()
    nvda = fake.stocks.pop("NVDA")
    p = await Paper(fake).start()

    def priced(stock):
        return [s for s in p.engine.quotes if s.startswith(f"{stock} ")]

    assert priced("AAPL") and priced("SPY") and not priced("NVDA")
    before = dict(p.engine.opening_mids)
    fake.stocks["NVDA"] = nvda
    for _ in range(3):
        await p.step()
    assert any(" 180C" in s for s in priced("NVDA"))
    assert before.items() <= p.engine.opening_mids.items()


@run
async def test_other_products_stay_simulated():
    p = await Paper().start()
    order = p.send("BUY", 1000, "EUR/USD")
    assert (order.status, order.venue) == ("FILLED", "SIM-FX")
    assert not p.fake.orders


@run
async def test_options_are_listed_around_the_real_price():
    p = await Paper().start()
    strikes = {i.strike for i in p.sim.listed.values() if i.underlying == "AAPL"}
    assert strikes == {260, 265, 270, 275, 280}
    assert p.engine.quotes[p.option()].bid == D("5.00")
    es = next(s for s in p.sim.listed if s.startswith("ES"))
    assert abs(p.engine.quotes[es].mid - D("690.01") * D("10.07")) < 5
    row = next(r for r in p.sim.snapshot().market if r.quote.symbol == es)
    assert abs(row.opening_mid - row.quote.mid) < 5  # no false move from the made-up price


@run
async def test_partial_fills_add_up_whatever_is_missed():
    p = await Paper(FakeAlpaca(fills=False)).start()
    order = p.send("BUY", 100, type="LIMIT", limit_price="270.00")
    await p.step()
    assert order.status == "WORKING"
    p.fake.fill(p.fake.last, 30, "270.00")
    await p.step()
    await p.step()
    assert (order.status, order.filled_quantity) == ("PARTIALLY_FILLED", 30)
    p.fake.fill(p.fake.last, 20, "269.90")
    p.fake.fill(p.fake.last, 50, "269.80")
    await p.step()
    assert (order.status, p.held()) == ("FILLED", 100)
    assert [f.price for f in p.engine.fills] == [D("270.00"), D("269.828571")]
    assert abs(order.average_price - D("269.88")) < D("0.00001")


@run
async def test_cancel():
    p = await Paper(FakeAlpaca(fills=False)).start()
    order = p.send("BUY", 100, type="LIMIT", limit_price="270.00")
    await p.step()
    p.engine.cancel(order.id)
    assert order.status == "PENDING_CANCEL"
    await p.step()
    assert (order.status, order.reason) == ("CANCELED", "Cancelled by user")


@run
async def test_a_fill_that_crosses_a_cancel_counts():
    p = await Paper(FakeAlpaca(fills=False)).start()
    order = p.send("BUY", 100, type="LIMIT", limit_price="270.00")
    await p.step()
    p.engine.cancel(order.id)
    p.fake.fill(p.fake.last, 100, "270.00")
    await p.step()
    assert (order.status, p.held()) == ("FILLED", 100)


@run
async def test_cancel_straight_after_sending():
    p = await Paper(FakeAlpaca(fills=False)).start()
    order = p.send("BUY", 100, type="LIMIT", limit_price="270.00")
    p.engine.cancel(order.id)
    await p.step()
    assert order.status == "CANCELED"
    assert not p.fake.orders  # it never left


@run
async def test_refusal_gives_alpacas_reason():
    p = await Paper().start()
    p.fake.refuse = "insufficient buying power"
    order = p.send("BUY", 100)
    await p.step()
    assert (order.status, order.reason) == ("REJECTED", "Alpaca: insufficient buying power")


@run
async def test_unreachable_means_not_sent():
    p = await Paper().start()
    p.fake.down = True
    order = p.send("BUY", 100)
    await p.broker.venue.settle()
    assert order.status == "REJECTED" and "not sent" in order.reason
    p.fake.down = False
    await p.step()
    assert not p.fake.orders and p.held() == 0


@run
async def test_lost_answer_to_an_order_that_arrived():
    p = await Paper().start()
    p.fake.lose = ["after"]
    order = p.send("BUY", 100)
    await p.step()
    assert (order.status, p.held(), len(p.fake.orders)) == ("FILLED", 100, 1)


@run
async def test_an_order_that_arrives_late_is_waited_for():
    p = await Paper().start()
    p.fake.lose = ["late"]
    order = p.send("BUY", 100)
    await p.step()
    assert (order.status, p.held(), len(p.fake.orders)) == ("FILLED", 100, 1)


@run
async def test_lost_answer_to_an_order_that_did_not_arrive():
    p = await Paper().start()
    p.fake.lose = ["before"]
    order = p.send("BUY", 100)
    await p.step()
    assert (order.status, len(p.fake.orders)) == ("REJECTED", 0)


@run
async def test_being_told_to_slow_down_is_not_a_failure():
    p = await Paper().start()
    p.fake.busy = 2
    order = p.send("BUY", 100)
    await p.step()
    assert (order.status, len(p.fake.orders)) == ("FILLED", 1)


@run
async def test_amend_after_a_partial_fill_sends_only_what_is_left():
    p = await Paper(FakeAlpaca(fills=False)).start()
    order = p.send("BUY", 100, type="LIMIT", limit_price="270.00")
    await p.step()
    p.fake.fill(p.fake.last, 30, "270.00")
    p.engine.amend(order.id, AmendRequest(quantity=150, limit_price="270.05"))
    await p.step()
    assert (order.quantity, order.limit_price, order.filled_quantity) == (150, D("270.05"), 30)
    assert order.status == "PARTIALLY_FILLED" and order.amendment is None
    first, second = p.fake.orders.values()
    assert (first["status"], second["qty"], second["limit_price"]) == ("canceled", "120", "270.05")
    p.fake.fill(second, 120, "270.05")
    await p.step()
    assert (order.status, p.held()) == ("FILLED", 150)
    assert abs(order.average_price - D("270.04")) < D("0.00001")


@run
async def test_amend_that_loses_to_a_fill():
    p = await Paper(FakeAlpaca(fills=False)).start()
    order = p.send("BUY", 100, type="LIMIT", limit_price="270.00")
    await p.step()
    p.engine.amend(order.id, AmendRequest(limit_price="270.05"))
    p.fake.fill(p.fake.last, 100, "270.00")
    await p.step()
    assert (order.status, p.held(), len(p.fake.orders)) == ("FILLED", 100, 1)


@run
async def test_reducing_an_order_below_what_has_just_filled():
    p = await Paper(FakeAlpaca(fills=False)).start()
    order = p.send("BUY", 100, type="LIMIT", limit_price="270.00")
    await p.step()
    p.engine.amend(order.id, AmendRequest(quantity=20))
    p.fake.fill(p.fake.last, 60, "270.00")
    await p.step()
    assert (order.status, order.quantity, order.filled_quantity) == ("FILLED", 60, 60)
    assert (p.held(), len(p.fake.orders)) == (60, 1)


@run
async def test_restart_while_reducing_below_what_has_filled():
    store, fake = Store(), FakeAlpaca(fills=False)
    p = await Paper(fake, store).start()
    order = p.send("BUY", 100, type="LIMIT", limit_price="270.00")
    await p.step()
    p.engine.amend(order.id, AmendRequest(quantity=20))
    await p.broker.venue.stop()  # before the amendment reaches Alpaca
    fake.fill(fake.last, 60, "270.00")
    p = await Paper(fake, store).start()
    order = p.engine.orders[order.id]
    assert (order.status, order.quantity, order.filled_quantity) == ("FILLED", 60, 60)
    assert p.held() == fake.positions["AAPL"] == 60  # counted once


@run
async def test_a_lost_cancel_is_asked_for_again():
    p = await Paper(FakeAlpaca(fills=False)).start()
    order = p.send("BUY", 100, type="LIMIT", limit_price="270.00")
    await p.step()
    p.fake.slow_cancel = True
    p.engine.amend(order.id, AmendRequest(quantity=50))
    await asyncio.sleep(0.01)
    p.fake.slow_cancel = False
    p.fake.last["status"] = "new"
    await p.step()
    assert [o["status"] for o in p.fake.orders.values()] == ["canceled", "new"]
    assert order.quantity == 50


@run
async def test_amend_refused_after_the_cancel_says_so():
    p = await Paper(FakeAlpaca(fills=False)).start()
    order = p.send("BUY", 100, type="LIMIT", limit_price="270.00")
    await p.step()
    p.fake.refuse = "insufficient buying power"
    p.engine.amend(order.id, AmendRequest(limit_price="270.05"))
    await p.step()
    assert order.status == "CANCELED"
    assert "original was cancelled" in order.reason and "buying power" in order.reason


@run
async def test_cancel_during_an_amend_sends_nothing_more():
    p = await Paper(FakeAlpaca(fills=False)).start()
    order = p.send("BUY", 100, type="LIMIT", limit_price="270.00")
    await p.step()
    p.fake.slow_cancel = True
    p.engine.amend(order.id, AmendRequest(limit_price="270.05"))
    await asyncio.sleep(0.01)  # Alpaca has the cancel, but has not confirmed it
    assert order.status == "WORKING" and order.amendment
    p.engine.cancel(order.id)
    p.fake.last["status"] = "canceled"
    await p.step()
    assert (order.status, len(p.fake.orders)) == ("CANCELED", 1)
    with pytest.raises(AmendRefused):
        p.engine.amend(order.id, AmendRequest(limit_price="270.06"))


@run
async def test_options_use_what_alpaca_takes():
    p = await Paper(FakeAlpaca(fills=False)).start()
    kill = p.send("BUY", 1, p.option(), type="LIMIT", limit_price="5.10", time_in_force="FOK")
    ioc = p.send("BUY", 2, p.option(), type="LIMIT", limit_price="5.10", time_in_force="IOC")
    await p.broker.venue.settle()
    assert kill.status == "REJECTED" and "fill-or-kill" in kill.reason
    assert (p.fake.last["time_in_force"], ioc.status) == ("day", "WORKING")
    p.fake.fill(p.fake.last, 1, "5.05")
    await p.step()
    await p.step()
    assert (ioc.status, ioc.filled_quantity) == ("CANCELED", 1)
    assert ioc.reason == "Unfilled remainder of IOC order"


@run
async def test_an_option_with_no_bid_can_still_be_sold():
    p = await Paper(FakeAlpaca(fills=False)).start()
    symbol = p.option()
    p.fake.options[to_alpaca(symbol)] = ("0", "0.05")
    await p.step()
    assert p.engine.quotes[symbol].bid == 0
    order = p.send("SELL", 1, symbol, type="LIMIT", limit_price="0.05")
    await p.step()
    assert order.status == "WORKING"


@run
async def test_orders_wait_for_fresh_prices():
    p = Paper()
    p.broker.venue.start()
    assert p.send("BUY", 1).reason == "No market data"
    store = Store()
    p = await Paper(store=store).start()
    p.send("BUY", 1)
    await p.step()
    p.engine.set_limits(dataclasses.replace(p.engine.limits, max_quote_age_seconds=0.001))
    p.sim.save_market()
    # A restart values what is held at the last price seen, but will not trade on it.
    again = Paper(p.fake, store)
    assert again.engine.funds().equity
    again.sim.tick()
    again.sim.snapshot()
    assert again.send("BUY", 1).reason == "Market data is stale"


@run
async def test_restart_catches_up():
    store, fake = Store(), FakeAlpaca(fills=False)
    p = await Paper(fake, store).start()
    working = p.send("BUY", 100, type="LIMIT", limit_price="270.00")
    lost = p.send("BUY", 10, type="LIMIT", limit_price="269.00")
    gone = p.send("BUY", 5, type="LIMIT", limit_price="268.00")
    await p.step()
    never = p.send("BUY", 7, type="LIMIT", limit_price="267.00")
    await p.broker.venue.stop()
    # While Mango is down, one order fills, one is cancelled and one vanishes.
    first, second, third = fake.orders.values()
    fake.fill(first, 100, "270.00")
    second["status"] = "expired"
    del fake.orders[third["id"]]

    again = await Paper(fake, store).start()
    now = again.engine.orders
    assert (now[working.id].status, again.held()) == ("FILLED", 100)
    assert (now[lost.id].status, now[lost.id].reason) == ("CANCELED", "Expired at Alpaca")
    assert "no record" in now[gone.id].reason
    assert (now[never.id].status, len(fake.orders)) == ("REJECTED", 2)


@pytest.mark.parametrize("moment", ["asked", "cancelled", "sent"])
def test_restart_in_the_middle_of_an_amend(moment):
    @run
    async def test():
        store, fake = Store(), FakeAlpaca(fills=False)
        p = await Paper(fake, store).start()
        order = p.send("BUY", 100, type="LIMIT", limit_price="270.00")
        await p.step()
        fake.fill(fake.last, 40, "270.00")
        await p.step()
        await p.broker.venue.stop()
        p.engine.amend(order.id, AmendRequest(limit_price="270.05"))
        if moment != "asked":
            fake.last["status"] = "canceled"
        if moment == "sent":
            fake._place({**{k: fake.last[k] for k in ("symbol", "side", "type", "time_in_force")},
                         "qty": "60", "limit_price": "270.05",
                         "client_order_id": fake.last["client_order_id"][:-1] + "2"})  # fmt: skip
            fake.fill(fake.last, 10, "270.05")

        again = await Paper(fake, store).start()
        order = again.engine.orders[order.id]
        if moment == "cancelled":
            assert order.status == "CANCELED" and "original was cancelled" in order.reason
            return
        assert (order.limit_price, order.amendment) == (D("270.05"), None)
        assert (fake.last["qty"], order.status) == ("60", "PARTIALLY_FILLED")
        fake.fill(fake.last, 60 - D(fake.last["filled_qty"]), "270.05")
        await again.step()
        assert (order.status, again.held()) == ("FILLED", 100)

    test()


@run
async def test_algorithms_wait_for_alpacas_answers():
    p = await Paper().start()
    p.sim.algos.start(AlgoRequest(client_order_id="t", strategy="TWAP", symbol="AAPL", side="BUY",
                                  quantity=100, minutes=1, slices=2))  # fmt: skip
    for _ in range(3):
        await p.step()
    assert (p.held(), len(p.fake.orders)) == (50, 1)  # the first slice, sent once
    p.sim.algos.cancel_all()
    p.sim.algos.start(AlgoRequest(client_order_id="x", strategy="EXIT", symbol="AAPL", side="SELL",
                                  quantity=50, take_profit="280", stop_loss="265"))  # fmt: skip
    await p.step()
    assert (p.fake.last["type"], p.fake.last["status"]) == ("limit", "new")
    p.fake.stocks["AAPL"] = ("264.00", "264.02")
    for _ in range(4):
        await p.step()
    # The target was cancelled before the stop was sent, and it closed exactly once.
    assert (p.held(), p.fake.positions["AAPL"]) == (0, 0)
    assert [o["status"] for o in p.fake.orders.values()] == ["filled", "canceled", "filled"]


@run
async def test_status_and_differences():
    p = await Paper().start()
    assert not p.broker.status().connected
    p.send("BUY", 100)
    await p.step()
    p.fake.positions["TSLA"] = D(-5)
    await p.broker.check_account()
    assert p.broker.status().differences == []  # might only be a fill on its way
    await p.broker.check_account()
    status = p.broker.status()
    assert status.connected and status.market_open and status.cash == 100_000
    assert [(d.symbol, d.mango, d.broker) for d in status.differences] == [("TSLA", 0, -5)]


@run
async def test_problems_are_shown_and_clear():
    fake = FakeAlpaca()
    fake.keys_ok = False
    p = Paper(fake)
    alpaca.POLL_SECONDS, before = 0.001, alpaca.POLL_SECONDS
    alpaca.CHECK_SECONDS, before_check = 0.001, alpaca.CHECK_SECONDS
    try:
        task = asyncio.create_task(p.broker.run())
        await asyncio.sleep(0.05)
        assert "did not accept the keys" in p.broker.status().problem
        fake.keys_ok = True
        await asyncio.sleep(0.2)
        assert p.broker.status().connected
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    finally:
        alpaca.POLL_SECONDS, alpaca.CHECK_SECONDS = before, before_check


def test_made_up_and_paper_trades_do_not_share_a_database():
    store = Store()
    Simulation(seed=1, store=store)
    with pytest.raises(WrongDatabase):
        Paper(store=store)
    store = Store()
    Paper(store=store)
    with pytest.raises(WrongDatabase):
        Simulation(seed=1, store=store)


def test_through_the_server():
    fake = FakeAlpaca()
    broker = alpaca.AlpacaPaper("key", "secret", fake)
    with TestClient(create_app(seed=1, broker=broker), base_url="http://127.0.0.1:8000") as client:
        def wait_for(ready):
            for _ in range(200):
                if ready(snapshot := client.get("/api/snapshot").json()):
                    return snapshot
                client.portal.call(asyncio.sleep, 0.05)
            raise AssertionError("timed out")

        wait_for(lambda s: s["listing"] == 2 and s["broker"]["connected"])
        body = {"client_order_id": "a", "symbol": "AAPL", "side": "BUY", "type": "MARKET",
                "quantity": "10"}  # fmt: skip
        assert client.post("/api/orders", json=body).json()["status"] == "PENDING_NEW"
        snapshot = wait_for(lambda s: s["orders"][0]["status"] == "FILLED")
        assert snapshot["positions"][0]["quantity"] == "10"


@run
async def test_routine_checks_leave_room_for_orders():
    http.REQUESTS_PER_MINUTE, http.ROUTINE_PER_MINUTE = 5, 3
    client = http.AlpacaClient("key", "secret", FakeAlpaca())

    async def in_time(**how):
        try:
            await asyncio.wait_for(client.request("GET", http.PAPER, "/v2/clock", **how), 0.05)
        except TimeoutError:
            return False
        return True

    assert [await in_time(routine=True) for _ in range(4)] == [True, True, True, False]
    assert [await in_time() for _ in range(3)] == [True, True, False]


def test_only_paper_and_data_addresses_exist():
    assert http.PAPER == "https://paper-api.alpaca.markets"
    assert http.DATA == "https://data.alpaca.markets"


@pytest.mark.parametrize("seed", range(8))
def test_random_trouble_never_loses_or_repeats_a_trade(seed):
    """Orders, cancels, amendments, fills, failures and restarts in any order:
    once everything is quiet, Mango holds exactly what Alpaca does."""

    @run
    async def test():
        dice = random.Random(seed)
        store, fake = Store(), FakeAlpaca(fills=False)
        p = await Paper(fake, store).start()
        for _ in range(120):
            fake.down = dice.random() < 0.1
            fake.slow_cancel = dice.random() < 0.2
            fake.busy = dice.choice([0, 0, 0, 1])
            fake.lose = dice.choices(["before", "after", None], [1, 2, 6], k=2)
            working = p.engine.open_orders()
            at_alpaca = [o for o in fake.orders.values() if o["status"] in
                         ("new", "partially_filled", "pending_cancel")]  # fmt: skip
            match dice.randrange(8):
                case 0 | 1:
                    p.send(dice.choice(["BUY", "SELL"]), dice.randrange(1, 50), type="LIMIT",
                           limit_price=dice.choice(["270.00", "270.10"]))  # fmt: skip
                case 2 if working:
                    p.engine.cancel(dice.choice(working).id)
                case 3 if working:
                    order = dice.choice(working)
                    try:
                        p.engine.amend(order.id, AmendRequest(
                            quantity=order.filled_quantity + dice.randrange(1, 60),
                            limit_price=dice.choice(["270.00", "270.05"])))  # fmt: skip
                    except AmendRefused:
                        pass
                case 4 | 5 if at_alpaca:
                    o = dice.choice(at_alpaca)
                    left = D(o["qty"]) - D(o["filled_qty"])
                    fake.fill(o, dice.randint(1, int(left)), "270.03")
                case 6 if dice.random() < 0.3:
                    await p.broker.venue.stop()
                    p = Paper(fake, store)
                    p.broker.venue.start()
                case _:
                    pass
            for o in fake.orders.values():
                if o["status"] == "pending_cancel" and dice.random() < 0.5:
                    o["status"] = "canceled"
            if dice.random() < 0.6:
                await asyncio.sleep(0.001)
                try:
                    await p.broker.poll_quotes()
                    await p.broker.venue.poll()
                except http.AlpacaError:
                    pass
                p.sim.tick()

        fake.down, fake.slow_cancel, fake.busy, fake.lose = False, False, 0, []
        for _ in range(4):
            for o in fake.orders.values():
                if o["status"] == "pending_cancel":
                    o["status"] = "canceled"
            await asyncio.sleep(0.03)
            await p.step()
        assert p.held() == fake.positions.get("AAPL", 0)
        still_open = {o["client_order_id"].split("-")[1] for o in fake.orders.values()
                      if o["status"] in ("new", "partially_filled")}  # fmt: skip
        assert still_open == {o.id for o in p.engine.open_orders()}
        assert all(o.filled_quantity <= o.quantity for o in p.engine.orders.values())
        spent = sum(D(o["filled_qty"]) * D(o["filled_avg_price"] or 0) for o in fake.orders.values())
        booked = sum(f.quantity * f.price for f in p.engine.fills)
        assert abs(spent - booked) < D("0.01")

    test()
