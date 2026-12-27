"""An example account: nine weeks of made-up trading in every product, to look around in.

It is made by running the real engine against the simulated market with the clock set
back, so everything in it happened the way it would have on screen.
"""

import logging
import os
import tempfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

from . import clock, dates
from .alerts import AlertRequest, Measure
from .algos import AlgoRequest
from .app import Simulation
from .domain import AmendRequest, ExitLevels, Order, OrderRequest, OrderStatus
from .rfq import RfqRequest
from .store import Store
from .stress import Shock

DAYS = 45
CHARTED_DAYS = 8  # calendar days with a price every five minutes, for the charts
OPEN, CLOSE = time(9, 30), time(16)
IN_THE_BOOKS = datetime(2026, 12, 23, 11, 30, tzinfo=dates.NEW_YORK)
MOVES_A_DAY = 2340  # of the simulated market, which gives each day a realistic range


class Clock:
    def __init__(self, at: datetime):
        self.at = at

    def __call__(self) -> datetime:
        return self.at


class Trader:
    """Shorthand for what the script below does. Symbols carry dates, so it names what
    it wants by product, and looks up the symbol of the day."""

    def __init__(self, sim: Simulation, clock: Clock):
        self.sim, self.clock, self.engine = sim, clock, sim.engine
        self._count = 0

    # --- Finding instruments ---

    def listed(self, prefix: str, n: int = 0) -> str:
        """The nth symbol listed today that starts like this, such as "ES" or "UST 10Y"."""
        return [s for s in self.sim.listed if s.startswith(prefix)][n]

    def option(self, stock: str, right: str, step: int = 0, expiry: int = 0) -> str:
        """`step` strikes above the middle one, in the nearest expiry or a later one."""
        found = [i for i in self.sim.listed.values() if i.underlying == stock and i.right == right]
        when = sorted({i.expiry for i in found})[expiry]
        chain = sorted((i for i in found if i.expiry == when), key=lambda i: i.strike)
        return chain[len(chain) // 2 + step].symbol

    def held(self, prefix: str) -> tuple[str, Decimal]:
        """What is held now under this symbol, or one that starts like it."""
        found = {
            s: p.quantity for s, p in self.engine.positions.items()
            if s.startswith(prefix) and p.quantity
        }  # fmt: skip
        symbol = prefix if prefix in found else next(iter(found))
        return symbol, found[symbol]

    def near(self, symbol: str, percent: float) -> Decimal:
        """A valid price this far from the market."""
        tick = self.engine.instruments[symbol].tick
        price = self.engine.quotes[symbol].mid * (1 + Decimal(str(percent)) / 100)
        return round(price / tick) * tick

    # --- Time ---

    def wait(self, seconds: float = 1) -> None:
        self.clock.at += timedelta(seconds=seconds)
        self.sim.tick()

    # --- Orders ---

    def order(self, side: str, quantity: int, symbol: str, note: str = "", **terms) -> Order:
        exit = terms.pop("exit", None)
        request = OrderRequest(
            client_order_id=self._id(), symbol=symbol, side=side, quantity=quantity,
            type="LIMIT" if {"limit_price", "limit_yield"} & terms.keys()
            else "STOP" if "stop_price" in terms else "MARKET",
            exit=ExitLevels(**exit) if exit else None, **terms,
        )  # fmt: skip
        order = self.sim.algos.enter(request)
        self._finish(order, note)
        return order

    def buy(self, quantity: int, symbol: str, note: str = "", **terms) -> Order:
        return self.order("BUY", quantity, symbol, note, **terms)

    def sell(self, quantity: int, symbol: str, note: str = "", **terms) -> Order:
        return self.order("SELL", quantity, symbol, note, **terms)

    def close(self, prefix: str, note: str = "") -> None:
        """All of it, if it is still there. A stop may have been first."""
        try:
            symbol, held = self.held(prefix)
        except StopIteration:
            return
        self.order("SELL" if held > 0 else "BUY", abs(held), symbol, note)

    def spread(self, note: str, *sides: tuple[str, int, str]) -> None:
        orders = self.engine.submit_together([
            OrderRequest(client_order_id=self._id(), symbol=symbol, side=side, type="MARKET", quantity=n)
            for side, n, symbol in sides
        ])  # fmt: skip
        self._finish(orders[0], note)

    def ask_dealers(self, side: str, quantity: int, symbol: str, note: str = "") -> None:
        rfq = self.sim.rfqs.ask(RfqRequest(symbol=symbol, side=side, quantity=quantity))
        for _ in range(4):
            self.wait()
        self._finish(self.sim.rfqs.accept(rfq.id, rfq.quotes[0].dealer), note)

    def algo(self, strategy: str, side: str, quantity: int, symbol: str, minutes: int = 0, **terms) -> None:
        """Runs it for a few minutes, if it is one that works over time."""
        if strategy == "TWAP":
            terms |= {"minutes": minutes}
        self.sim.algos.start(
            AlgoRequest(client_order_id=self._id(), strategy=strategy, side=side,
                        quantity=quantity, symbol=symbol, **terms)
        )  # fmt: skip
        for _ in range(minutes * 6):
            self.wait(10)

    def protect(self, prefix: str, **levels) -> None:
        symbol, held = self.held(prefix)
        self.algo("EXIT", "SELL" if held > 0 else "BUY", abs(held), symbol, **levels)

    def cancel(self, order: Order) -> None:
        if order.status.is_open:
            self.engine.cancel(order.id)

    def alert(self, symbol: str, percent: float) -> None:
        self.sim.alerts.add(
            AlertRequest(symbol=symbol, price=self.near(symbol, percent)),
            self.engine.quotes, self.engine.instruments[symbol],
        )  # fmt: skip

    def _finish(self, order: Order, note: str) -> None:
        """A large market order takes a few seconds, as only so much is on offer at once."""
        for _ in range(60):
            if order.type != "MARKET" or not order.status.is_open:
                break
            self.wait()
        if note:
            self.engine.set_note(order.id, note)

    def _id(self) -> str:
        self._count += 1
        return f"example-{self._count}"


@dataclass(frozen=True)
class Step:
    day: int  # trading days since the start
    at: time
    do: Callable[[Trader], object]


def script() -> list[Step]:
    """What happens, a product at a time. Notes say why, as a trader might."""
    steps: list[Step] = []

    def on(day: int, at: str, *actions: Callable[[Trader], object]) -> None:
        steps.extend(Step(day, time.fromisoformat(at), do) for do in actions)

    # --- Stocks ---
    on(0, "09:45", lambda t: t.buy(1000, "AAPL", "Core holding. Also cover for calls I sell"))
    on(1, "10:35", lambda t: t.buy(800, "SPY", "The whole market in one trade"))
    on(2, "11:00", lambda t: t.sell(500, "TSLA", "Short: ran up too far, too fast"))
    on(3, "10:00", lambda t: t.buy(2000, "XOM", "Oil producer, to go with the crude trade"))
    on(5, "10:00", lambda t: t.algo("TWAP", "BUY", 3000, "IWM", minutes=10, slices=10))
    on(6, "14:35", lambda t: t.buy(200_000, "AAPL", "Typed too many zeros. The limit caught it"))
    on(8, "10:30", lambda t: [
        t.buy(100, "MSFT", "Scaling in, a bit lower each time", limit_price=t.near("MSFT", -p))
        for p in (0.3, 0.7, 1.1, 1.5, 1.9)
    ])  # fmt: skip
    on(9, "15:00", lambda t: t.close("TSLA", "Covered the short"))
    on(10, "10:00", lambda t: t.buy(
        1500, "NVDA", "Momentum, with a stop that follows it up", exit={"trail_by": t.near("NVDA", -96)}
    ))  # fmt: skip
    on(12, "11:30", lambda t: t.buy(
        700, "JPM", "Banks before earnings. Risking 2% to make 4%",
        exit={"stop_loss": t.near("JPM", -2), "take_profit": t.near("JPM", 4)},
    ))  # fmt: skip
    on(14, "15:55", lambda t: [
        t.cancel(o) for o in t.engine.open_orders() if o.symbol == "MSFT"
    ])  # fmt: skip
    on(15, "14:00", lambda t: t.close("XOM", "Oil thesis played out"))
    on(18, "10:00", lambda t: t.algo(
        "WAIT", "BUY", 600, "GOOGL", when_symbol="GOOGL", when_price=t.near("GOOGL", -0.5)
    ))  # fmt: skip
    on(20, "10:15", lambda t: t.buy(300, "META", "Earnings play"))
    on(22, "11:00", lambda t: t.sell(400, "AAPL", "Taking some off"))
    on(24, "13:30", lambda t: t.close("MSFT", "Half-hearted idea, out"))
    on(28, "10:00", lambda t: t.close("META", "Did not work. Out as planned"))
    on(30, "10:00", lambda t: t.sell(700, "QQQ", "Short tech against my long stocks"))
    on(36, "14:30", lambda t: t.close("QQQ", "Closing the tech hedge"))
    on(40, "10:00", lambda t: t.algo(
        "ICEBERG", "BUY", 1200, "AMZN", minutes=4,
        display_quantity=200, limit_price=t.near("AMZN", 0.2),
    ))  # fmt: skip
    on(41, "10:00", lambda t: t.buy(400, "TSLA", "Back in, long this time"))
    on(42, "10:00", lambda t: t.protect("TSLA", stop_loss=t.near("TSLA", -6), take_profit=t.near("TSLA", 9)))

    # --- Options ---
    on(0, "10:30", lambda t: t.sell(5, t.option("AAPL", "C", 1), "Covered call: paid to wait"))
    on(1, "11:30", lambda t: t.buy(8, t.option("SPY", "P", -1), "Insurance for the 800 SPY"))
    on(4, "11:00", lambda t: t.spread(
        "Bull call spread: cheaper than the call alone, with a cap",
        ("BUY", 10, t.option("NVDA", "C", 0)), ("SELL", 10, t.option("NVDA", "C", 2)),
    ))  # fmt: skip
    on(6, "10:00", lambda t: t.spread(
        "Straddle: something will happen, not sure which way",
        ("BUY", 3, t.option("TSLA", "C")), ("BUY", 3, t.option("TSLA", "P")),
    ))  # fmt: skip
    on(11, "10:30", lambda t: t.spread(
        "Iron condor: paid if SPY stays in its range",
        ("BUY", 5, t.option("SPY", "P", -2)), ("SELL", 5, t.option("SPY", "P", -1)),
        ("SELL", 5, t.option("SPY", "C", 1)), ("BUY", 5, t.option("SPY", "C", 2)),
    ))  # fmt: skip
    on(13, "14:00", lambda t: [t.close("TSLA 2", "Closing the straddle") for _ in range(2)])
    on(17, "10:30", lambda t: t.buy(4, t.option("QQQ", "C", -1), "In the money call instead of 400 shares"))
    on(19, "11:30", lambda t: t.sell(3, t.option("NVDA", "P", -1), "Paid to maybe buy NVDA lower"))
    on(33, "10:30", lambda t: t.sell(
        max(int(t.held("AAPL")[1]) // 100, 1), t.option("AAPL", "C", 1), "Covered call on what I have left"
    ))
    on(35, "11:00", lambda t: t.buy(8, t.option("SPY", "P", 0), "Insurance again, at the money"))
    on(38, "10:30", lambda t: t.spread(
        "Iron condor on QQQ, small",
        ("BUY", 3, t.option("QQQ", "P", -2)), ("SELL", 3, t.option("QQQ", "P", -1)),
        ("SELL", 3, t.option("QQQ", "C", 1)), ("BUY", 3, t.option("QQQ", "C", 2)),
    ))  # fmt: skip
    on(41, "11:30", lambda t: t.spread(
        "Straddle before the product launch",
        ("BUY", 4, t.option("NVDA", "C")), ("BUY", 4, t.option("NVDA", "P")),
    ))  # fmt: skip
    on(42, "13:30", lambda t: t.spread(
        "Butterfly: cheap bet that TSLA ends near the middle",
        ("BUY", 2, t.option("TSLA", "C", -1)), ("SELL", 4, t.option("TSLA", "C", 0)),
        ("BUY", 2, t.option("TSLA", "C", 1)),
    ))  # fmt: skip

    # --- Futures ---
    on(0, "11:00", lambda t: t.buy(3, t.listed("ES"), "Long the S&P with little cash"))
    on(2, "10:00", lambda t: t.sell(4, t.listed("CL"), "Crude looks heavy. Holding to expiry"))
    on(7, "11:30", lambda t: t.close("ES", "Out of the S&P"))
    on(13, "10:00", lambda t: t.buy(10, t.listed("ZN"), "Notes: yields should come down"))
    on(16, "10:30", lambda t: t.sell(4, t.listed("ES"), "Hedge for the stocks"))
    on(19, "14:30", lambda t: t.close("ZN", "Done with notes"))
    on(29, "10:00", lambda t: t.buy(5, t.listed("CL"), "Crude again, long, with a stop",
                                    exit={"stop_loss": t.near(t.listed("CL"), -4)}))  # fmt: skip
    on(34, "10:00", lambda t: [
        t.close("ES", "Roll: out of the old contract"),
        t.sell(3, t.listed("ES", -1), "Roll: into the next one, one fewer"),
    ])  # fmt: skip
    on(39, "11:30", lambda t: t.buy(8, t.listed("ZN", -1), "Notes to offset the short 30-year"))
    on(42, "11:00", lambda t: t.sell(2, t.listed("CL", -1), "Short crude, next month"))

    # --- Bonds ---
    on(0, "13:30", lambda t: t.buy(5_000_000, t.listed("UST 10Y"), "Ten years at a yield I like"))
    on(1, "13:30", lambda t: t.buy(10_000_000, t.listed("UST 2Y"), "Parking money, low risk"))
    on(3, "11:00", lambda t: t.ask_dealers("BUY", 10_000_000, t.listed("UST 5Y"), "Too big for the screen, so asked dealers"))
    on(8, "13:30", lambda t: t.buy(
        2_000_000, t.listed("UST 30Y"), "Only if it yields at least this",
        limit_yield=round(Decimal(t.engine.analytics[t.listed("UST 30Y")].yield_pct), 3) - Decimal("0.01"),
    ))  # fmt: skip
    on(12, "10:00", lambda t: t.sell(5_000_000, t.held("UST 2Y")[0], "Half of the 2-year"))
    on(21, "11:00", lambda t: t.close("UST 30Y", "Out of the long end"))
    on(24, "11:00", lambda t: t.ask_dealers("SELL", *reversed(t.held("UST 5Y")), "Sold back to a dealer"))
    on(27, "10:30", lambda t: [
        t.buy(10_000_000, t.listed("UST 2Y"), "Steepener: long the 2-year..."),
        t.sell(1_000_000, t.listed("UST 30Y"), "...short the 30-year, for the same DV01"),
    ])  # fmt: skip
    on(37, "14:00", lambda t: t.buy(3_000_000, t.listed("UST 5Y"), "Middle of the curve"))

    # --- Repo ---
    on(0, "13:40", lambda t: t.buy(5_000_000, t.listed("REPO GC 1W"), "Borrowing to pay for the 10-year"))
    on(2, "13:30", lambda t: t.sell(20_000_000, t.listed("REPO GC O/N"), "Lending spare cash overnight"))
    on(5, "13:30", lambda t: t.buy(5_000_000, t.listed("REPO GC 1W"), "Another week of funding"))
    on(6, "11:00", lambda t: t.sell(10_000_000, t.listed("REPO GC 1M"), "A month at a fixed rate"))
    on(9, "10:30", lambda t: t.sell(5_000_000, t.listed("REPO 10Y O/N"), "Need the 10-year itself, so I earn less"))
    on(15, "11:00", lambda t: t.ask_dealers("BUY", 50_000_000, t.listed("REPO GC 1W"), "Large, so asked dealers"))
    on(23, "13:30", lambda t: t.buy(15_000_000, t.listed("REPO GC O/N"), "One night only"))
    on(32, "13:30", lambda t: t.sell(25_000_000, t.listed("REPO GC 1M"), "Lending into the new year"))
    on(42, "13:40", lambda t: t.buy(10_000_000, t.listed("REPO GC 1W"), "Funding for the bonds"))
    on(43, "13:30", lambda t: t.sell(8_000_000, t.listed("REPO 10Y O/N"), "Borrowing the 10-year for a day"))

    # --- Yields ---
    on(1, "10:00", lambda t: t.buy(20, t.listed("10Y"), "Yields up"))
    on(6, "13:30", lambda t: t.close("10Y", "Took it"))
    on(14, "10:30", lambda t: t.sell(30, t.listed("10Y"), "Yields down. Holding to expiry"))
    on(29, "13:30", lambda t: t.buy(15, t.listed("10Y"), "Yields up again"))
    on(31, "11:30", lambda t: t.buy(10, t.listed("10Y", -1), "Next month, with a target and a stop", exit={
        "take_profit": t.near(t.listed("10Y", -1), 6), "stop_loss": t.near(t.listed("10Y", -1), -5)}))  # fmt: skip
    on(37, "10:00", lambda t: t.close(t.listed("10Y"), "Enough of that"))
    on(42, "10:15", lambda t: t.sell(12, t.listed("10Y"), "Yields down into the new year"))

    # --- Forex ---
    on(0, "10:00", lambda t: t.buy(500_000, "EUR/USD", "Long the euro"))
    on(3, "13:30", lambda t: t.sell(1_000_000, "USD/JPY", "Yen should recover"))
    on(4, "10:00", lambda t: t.sell(300_000, "EUR/USD", "Some of it off"))
    on(7, "10:00", lambda t: t.buy(400_000, "GBP/USD", "Sterling, with a stop", exit={"stop_loss": t.near("GBP/USD", -0.6)}))
    on(11, "13:30", lambda t: t.close("USD/JPY", "Yen trade closed"))
    on(17, "13:30", lambda t: t.close("EUR/USD", "Flat in euros"))
    on(23, "10:30", lambda t: t.buy(2_000_000, "USD/JPY", "Only on a dip", limit_price=t.near("USD/JPY", -0.15)))
    on(34, "11:00", lambda t: t.sell(750_000, "EUR/USD", "Dollar strength"))
    on(40, "11:30", lambda t: t.buy(600_000, "GBP/USD", "Sterling against the euro"))

    # --- The account ---
    on(0, "09:35", *(
        lambda t, s=s: t.sim.watch(s, True)
        for s in ("AAPL", "SPY", "NVDA", "EUR/USD", "USD/JPY")
    ))  # fmt: skip
    on(16, "09:35", lambda t: t.engine.transfer(Decimal(2_000_000)))
    on(31, "09:35", lambda t: t.engine.transfer(Decimal(-500_000)))
    on(44, "09:40",
       lambda t: t.sim.watch(t.listed("ES"), True),
       lambda t: t.sim.watch(t.listed("UST 10Y"), True),
       lambda t: t.alert("AAPL", 3), lambda t: t.alert("AAPL", -3),
       lambda t: t.alert(t.listed("ES"), -2), lambda t: t.alert("USD/JPY", 1),
       lambda t: t.alert(t.listed("UST 10Y"), -1),
       lambda t: t.sim.alerts.add(
           AlertRequest(measure=Measure.TODAY, amount=-50_000), t.engine.quotes,
           account=t.sim.account_figures()),
       lambda t: t.sim.baskets.put("Big tech", "buy, 100, AAPL\nbuy, 100, MSFT\nbuy, 100, GOOGL\nbuy, 50, META"),
       lambda t: t.sim.baskets.put("Balanced start", f"buy, 100, SPY\nbuy, 1000000, {t.listed('UST 10Y')}\nbuy, 50000, EUR/USD"),
       lambda t: t.sim.scenarios.put("Bad week", Shock(stocks_pct=-7, volatility_points=8, yields_bp=30)),
       lambda t: t.sim.scenarios.put("Quiet month", Shock(stocks_pct=1, volatility_points=-3)))  # fmt: skip
    # Left working, so that there is something to change and cancel.
    on(44, "10:00",
       lambda t: t.buy(200, "AAPL", "More, if it dips", limit_price=t.near("AAPL", -2)),
       lambda t: t.sell(400, "SPY", "Take profit on half", limit_price=t.near("SPY", 2.5)),
       lambda t: t.buy(1_000_000, t.listed("UST 10Y"), "Add on weakness", limit_price=t.near(t.listed("UST 10Y"), -0.6)),
       lambda t: t.sell(500_000, "USD/JPY", "Trim into strength", limit_price=t.near("USD/JPY", 0.8)),
       lambda t: t.algo("WAIT", "BUY", 500, "MSFT", when_symbol="SPY", when_price=t.near("SPY", -1.5)),
       lambda t: t.engine.amend(t.buy(300, "JPM", "Bid raised once", limit_price=t.near("JPM", -3)).id,
                                AmendRequest(limit_price=t.near("JPM", -2.5))))  # fmt: skip
    return sorted(steps, key=lambda s: (s.day, s.at))


def _moments(until: datetime) -> Iterable[tuple[int, datetime]]:
    """When to look at the market, as (day, time), up to `until`."""
    last = until.astimezone(dates.NEW_YORK).date()
    while not dates.is_trading_day(last) or datetime.combine(last, OPEN, dates.NEW_YORK) > until:
        last -= timedelta(days=1)
    for n in range(DAYS):
        day = dates.add_trading_days(last, n - DAYS + 1)
        minutes = 5 if (last - day).days < CHARTED_DAYS else 65
        at, close = (datetime.combine(day, t, dates.NEW_YORK) for t in (OPEN, CLOSE))
        while at <= min(close, until):
            yield n, at.astimezone(UTC)
            at += timedelta(minutes=minutes)


def build(path: Path, until: datetime | None = None, seed: int = 9) -> None:
    """Make the account, with its last prices from `until` or the last close before it."""
    until = until or clock.now()
    moments = list(_moments(until))
    watch = Clock(moments[0][1])
    left = script()
    # Made elsewhere first, so that a file with this name is always complete.
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as folder, clock.told_by(watch):
        part = Path(folder) / path.name
        sim = Simulation(seed, Store(part))
        trader = Trader(sim, watch)
        for n, (day, at) in enumerate(moments):
            apart = (at - moments[n - 1][1]).seconds // 60 if n and moments[n - 1][0] == day else 5
            for _ in range(MOVES_A_DAY * apart // 390):
                sim.market.tick(())
            watch.at = max(at, watch.at)
            sim.tick()
            local = watch.at.astimezone(dates.NEW_YORK).time()
            while left and (left[0].day < day or (left[0].day == day and left[0].at <= local)):
                left.pop(0).do(trader)
            sim.save_market()
        sim.store.close()
        # Left behind if Mango was stopped abruptly, and they belong to the old file.
        for old in ("-wal", "-shm", "-journal"):
            path.with_name(path.name + old).unlink(missing_ok=True)
        os.replace(part, path)
    logging.getLogger(__name__).info("Made %s", path)
