"""HTTP and WebSocket API, and the wiring for the simulated market."""

import asyncio
import contextlib
import csv
import dataclasses
import io
import itertools
import json
import logging
import sqlite3
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, TypeAdapter, field_validator

from . import dates, statement
from .alerts import Alert, AlertBook, AlertRefused, AlertRequest, Measure
from .algos import (
    Algo,
    AlgoManager,
    AlgoRefused,
    AlgoRequest,
    AlgoView,
    UnknownAlgo,
)
from .alpaca import AlpacaPaper, BrokerStatus
from .analytics import Analytics
from .costs import CostGroup
from .domain import (
    AmendRequest,
    AssetClass,
    CashInterest,
    ExitLevels,
    Fill,
    Instrument,
    Order,
    OrderRequest,
    Quote,
    Settlement,
    Side,
    Transfer,
    now,
    side_label,
)
from .engine import (
    Account,
    AmendRefused,
    DuplicateOrder,
    Engine,
    PositionView,
    SpreadRefused,
    TransferRefused,
    UnknownOrder,
    Upcoming,
)
from .instruments import OPTION_STRIKE_STEP, build_catalog
from .local_only import LocalOnly
from .margin import Funds
from .market_data import SimulatedMarket
from .rfq import Rfq, RfqDesk, RfqRefused, RfqRequest, UnknownRfq
from .risk import RiskLimits, Usage
from .saved import Name, Saved, TooMany
from .store import Store
from .stress import SCENARIOS, Shock, StressResult
from .trades import ClosedTrade, TradeStats, breakdown
from .trades import Group as TradeGroup
from .trades import stats as trade_stats
from .value_at_risk import ValueAtRisk
from .venues.simulated import SimulatedVenue
from .what_if import WhatIf

log = logging.getLogger(__name__)

TICK_SECONDS = 0.5
SAVE_MARKET_EVERY = 10  # ticks
CHART_EVERY = 4  # ticks
CHART_POINTS = 1800  # an hour
SAVE_PRICES_EVERY = timedelta(minutes=5)
DAYS_SHOWN = 90
HISTORY = 200  # closed orders and fills sent to the screen
FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "dist"

# USD per share or contract. The rest trade on spread alone.
COMMISSIONS = {
    AssetClass.EQUITY: Decimal("0.005"),
    AssetClass.OPTION: Decimal("0.65"),
    AssetClass.FUTURE: Decimal("2.25"),
    AssetClass.YIELD: Decimal("0.50"),
}


@dataclass(frozen=True)
class MarketRow:
    quote: Quote
    opening_mid: Decimal
    listed: bool  # false for something held from an earlier day
    analytics: Analytics | None
    # Initial margin per unit, in USD, to go long and to go short.
    margin_long: Decimal | None
    margin_short: Decimal | None


@dataclass(frozen=True)
class Backups:
    folder: str
    files: list[str]  # newest first


@dataclass(frozen=True)
class Day:
    """One trading day. Amounts are for that day alone."""

    date: date
    net_pnl: Decimal
    price_gains: Decimal
    interest: Decimal
    commission: Decimal
    total: Decimal  # since the start, at the end of the day


@dataclass(frozen=True)
class Snapshot:
    market: list[MarketRow]
    orders: list[Order]
    fills: list[Fill]
    positions: list[PositionView]
    account: Account
    funds: Funds
    transfers: list[Transfer]
    cash_interest: list[CashInterest]
    settlements: list[Settlement]
    upcoming: list[Upcoming]
    algos: list[AlgoView]
    alerts: list[Alert]
    watchlist: list[str]  # in the order added
    rfqs: list[Rfq]
    limits: RiskLimits
    usage: Usage
    stress: list[StressResult]
    own_scenarios: list[str]  # those in `stress` that the user added
    closed_trades: list[ClosedTrade]  # newest first
    trade_stats: TradeStats
    days: list[Day]  # newest first; the first is today so far
    kill_switch: bool
    loss_stopped: bool  # today's loss reached its limit
    now: datetime
    trade_date: date
    listing: int  # instruments change when this does
    broker: BrokerStatus | None  # None when everything is simulated


Basket = Annotated[list[OrderRequest], Field(min_length=1, max_length=500)]


class Trade(BaseModel):
    symbol: str
    side: Side
    quantity: Annotated[Decimal, Field(gt=0, max_digits=14)]


class Note(BaseModel):
    note: str = Field(max_length=500)


class SavedBasket(BaseModel):
    """As typed on screen. It is only checked when it is used."""

    name: Name
    text: Annotated[str, Field(min_length=1, max_length=50_000)]


class SavedScenario(BaseModel):
    name: Name
    shock: Shock


class Watch(BaseModel):
    symbol: str
    watched: bool


class AcceptQuote(BaseModel):
    dealer: str


class TransferRequest(BaseModel):
    """In USD, negative to withdraw."""

    amount: Annotated[Decimal, Field(max_digits=14, decimal_places=2)]

    @field_validator("amount")
    @classmethod
    def _not_zero(cls, amount: Decimal) -> Decimal:
        if not amount:
            raise ValueError("Give an amount")
        return amount


class NewAccount(BaseModel):
    cash: Annotated[Decimal, Field(ge=1000, le=10**11, decimal_places=2)]


class KillSwitch(BaseModel):
    engaged: bool


snapshot_json = TypeAdapter(Snapshot)
quotes_json = TypeAdapter(list[Quote])
account_json = TypeAdapter(Account)


def matches(words: str, text: str) -> bool:
    text = text.lower()
    return all(word in text for word in words.lower().split())


def _ms(at: datetime) -> int:
    return int(at.timestamp() * 1000)


def to_csv(kind: type, rows: list, leave_out: tuple[str, ...] = ()) -> str:
    names = [f.name for f in dataclasses.fields(kind) if f.name not in leave_out]

    def text(value: object) -> object:
        # Plain digits: spreadsheets misread 1E+3, and full precision is noise.
        if isinstance(value, Decimal):
            return f"{round(value, 10).normalize():f}"
        return value.isoformat() if isinstance(value, date) else value

    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(names)
    writer.writerows([text(getattr(row, name)) for name in names] for row in rows)
    return out.getvalue()


class Span(StrEnum):
    """How far back a price chart goes."""

    HOUR = "hour"
    DAY = "day"
    WEEK = "week"

    @property
    def length(self) -> timedelta:
        return timedelta(**{f"{self}s": 1})


class Export(StrEnum):
    POSITIONS = "positions"
    ORDERS = "orders"
    FILLS = "fills"
    EVENTS = "events"
    TRADES = "trades"


class WrongDatabase(Exception):
    pass


class Simulation:
    """An engine connected to a simulated market.

    With a broker, its products use real prices and go to its paper account, and
    the rest stay simulated.
    """

    def __init__(
        self,
        seed: int | None = None,
        store: Store | None = None,
        broker: AlpacaPaper | None = None,
    ):
        self.store = store or Store()
        self.broker = broker
        self._seed = seed
        self._claim_store()
        self.market = SimulatedMarket(seed)
        if saved := self.store.get("market"):
            self.market.restore(saved)
        self.listed = build_catalog(dates.trade_date(), self.market.prices)
        self.listing = 1
        at_broker = broker.products if broker else ()
        self.venues = {
            asset: SimulatedVenue(
                f"SIM-{asset}", lambda qty, rate=COMMISSIONS.get(asset, Decimal(0)): qty * rate
            )
            for asset in AssetClass
            if asset not in at_broker
        }
        self.engine = Engine(
            self.listed, self.venues | {a: broker.venue for a in at_broker}, store=self.store
        )
        # Stocks with options whose real price is still awaited. The options are listed
        # around it, so they are not priced until then.
        self._awaited = set(OPTION_STRIKE_STEP) if broker else set()
        if broker:
            broker.attach(self._broker_tag(), self._held_at_broker)
            # Old prices, to value positions until new ones arrive. The
            # stale-data check stops anything trading on them.
            saved = self.store.get("broker_quotes")
            self._never_priced = saved is None
            if saved:
                self.engine.on_quotes(
                    q for q in quotes_json.validate_json(saved)
                    if q.symbol in self.engine.instruments  # some may no longer be listed
                )  # fmt: skip
        self.algos = AlgoManager(self.engine)
        self.alerts = AlertBook(self.store)
        self.rfqs = RfqDesk(self.engine, seed)
        self.baskets = Saved(self.store, "baskets", str)
        self.scenarios = Saved(self.store, "scenarios", Shock)
        self.watchlist: list[str] = json.loads(self.store.get("watchlist") or "[]")
        # Mid prices for the chart, as (milliseconds, price). Those for longer charts are
        # further apart, and kept in the store.
        self._prices_saved_at: datetime | None = None
        self.history: defaultdict[str, deque[tuple[int, float]]] = defaultdict(
            lambda: deque(maxlen=CHART_POINTS)
        )
        self._ticks = itertools.count()
        self._closed_days = self._load_closed_days()
        self.alerts.drop(self.engine.is_closed)
        self._update_quotes()
        self.engine.resume()
        self.algos.stop_interrupted()
        self.store.back_up(dates.trade_date())
        self.engine.roll(self.listed)
        if saved := self.store.get("opening_mids"):
            day, mids = json.loads(saved)
            if day == self.engine.date.isoformat():
                self.engine.opening_mids |= {s: Decimal(mid) for s, mid in mids.items()}

    # --- The broker ---

    def _claim_store(self) -> None:
        """Keep made-up trades and those at a broker in separate databases."""
        mine = self.broker.venue.name if self.broker else "simulated"
        used = self.store.get("trade_date") is not None
        owner = self.store.get("trades_at") or ("simulated" if used else mine)
        if owner != mine:
            raise WrongDatabase(f"it holds {owner} trades, and this run is {mine}")
        self.store.put("trades_at", mine)

    def _broker_tag(self) -> str:
        """Marks this database's orders at the broker, as order numbers repeat."""
        tag = self.store.get("broker_tag") or uuid.uuid4().hex[:12]
        self.store.put("broker_tag", tag)
        return tag

    def _held_at_broker(self) -> dict[str, Decimal]:
        return {
            s: p.quantity for s, p in self.engine.positions.items()
            if p.instrument.asset_class in self.broker.products
        }  # fmt: skip

    def _broker_quotes(self, wanted: set[str]) -> list[Quote]:
        """Real prices that have arrived, after asking for the next ones."""
        self.broker.wanted = wanted
        quotes = [q for q in self.broker.take_quotes() if q.symbol in wanted]
        for q in quotes:
            if self.engine.instruments[q.symbol].asset_class is AssetClass.EQUITY:
                self.market.follow(q.symbol, float(q.mid))
        return quotes

    def _save_broker_quotes(self) -> None:
        quotes = [
            q for s, q in self.engine.quotes.items()
            if self.engine.instruments[s].asset_class in self.broker.products
        ]  # fmt: skip
        self.store.put("broker_quotes", quotes_json.dump_json(quotes).decode())

    def _relist(self) -> None:
        self.listed = build_catalog(dates.trade_date(), self.market.prices)
        self.listing += 1

    def tick(self) -> None:
        if dates.trade_date() != self.engine.date:
            self.store.back_up(dates.trade_date())
            self._closed_days = self._load_closed_days()
            self._relist()
            self.engine.roll(self.listed)
            self.alerts.drop(self.engine.is_closed)
            for symbol in self.history.keys() - self.engine.quotes.keys():
                del self.history[symbol]
        self._update_quotes()
        self.check_loss()
        self.algos.tick()
        self.alerts.tick(
            self.engine.quotes, self.account_figures() if self.alerts.watches_account else {}
        )
        self.rfqs.tick()

    def _update_quotes(self) -> None:
        instruments = self.engine.instruments
        quoted = self.engine.needs_quotes(
            self.listed.keys() | self.alerts.waiting_for() | self.algos.waiting_for()
        )
        real: list[Quote] = []
        if self.broker:
            at_broker = {s for s in quoted if instruments[s].asset_class in self.broker.products}
            quoted -= at_broker
            if self._awaited:  # do not ask about options that may not stay listed
                held = self.engine.needs_quotes(set())
                at_broker = {
                    s for s in at_broker
                    if s in held or instruments[s].underlying not in self._awaited
                }  # fmt: skip
            real = self._broker_quotes(at_broker)
        # Catalogue order, so the screen does not shuffle.
        simulated = self.market.tick(i for s, i in instruments.items() if s in quoted)
        quotes = [*real, *simulated]
        new = any(q.symbol not in self.engine.quotes for q in real)
        self.engine.on_quotes(quotes)
        if new:  # before anything can trade on it, as a position needs a price
            self._save_broker_quotes()
        if arrived := self._awaited & self.market.real:
            self._start_on_real_prices(arrived)
        if next(self._ticks) % CHART_EVERY == 0:
            for q in quotes:
                self.history[q.symbol].append((_ms(q.ts), float(q.mid)))
        self._save_prices()
        for quote in simulated:
            self.venues[instruments[quote.symbol].asset_class].on_quote(quote)

    def _save_prices(self) -> None:
        at = now()
        if self._prices_saved_at and at - self._prices_saved_at < SAVE_PRICES_EVERY:
            return
        self._prices_saved_at = at
        # Leaving out what has not moved for want of new prices, as when a market is shut.
        mids = {
            s: float(q.mid) for s, q in self.engine.quotes.items() if at - q.ts < SAVE_PRICES_EVERY
        }  # fmt: skip
        self.store.save_prices(_ms(at), mids, forget_before=_ms(at - Span.WEEK.length))

    def past_prices(self, symbol: str, span: Span) -> list[tuple[int, float]]:
        """Mid prices for a chart, oldest first, as (milliseconds, price)."""
        saved = self.store.prices(symbol, _ms(now() - span.length))
        if span is not Span.HOUR:
            return saved
        live = self.history.get(symbol, ())
        return [p for p in saved if not live or p[0] < live[0][0]] + list(live)

    def _start_on_real_prices(self, arrived: set[str]) -> None:
        """List options around the real prices of these stocks, now that they are known."""
        self._awaited -= arrived
        self._relist()
        self.engine.relist(self.listed)
        if self._never_priced and "SPY" in arrived:
            # The simulated S&P future has just jumped to follow it. The day's
            # changes start here, not from the made-up starting prices.
            self.engine.opening_mids = {s: q.mid for s, q in self.engine.quotes.items()}

    def _load_closed_days(self) -> list[tuple[date, Account]]:
        """Accounts at the end of each day before the current one, oldest first."""
        today = dates.trade_date()
        return [
            (day, account_json.validate_json(body))
            for text, body in self.store.days(DAYS_SHOWN + 1)
            if (day := date.fromisoformat(text)) < today
        ]

    def _days(self, today: Account) -> list[Day]:
        accounts = [*self._closed_days, (self.engine.date, today)]
        days = []
        before = None
        for day, account in accounts:
            def change(measure, now=account, then=before) -> Decimal:
                return measure(now) - (measure(then) if then else 0)

            days.append(
                Day(
                    date=day,
                    net_pnl=change(lambda a: a.net_pnl),
                    price_gains=change(lambda a: a.unrealized + a.realized),
                    interest=change(lambda a: a.carry),
                    commission=change(lambda a: a.commission),
                    total=account.net_pnl,
                )
            )
            before = account
        # The oldest was only loaded to measure the next one against.
        return days[::-1][:DAYS_SHOWN]

    def _result_today(self) -> Decimal:
        so_far = self.engine.account(self.engine.position_views()).net_pnl
        return so_far - (self._closed_days[-1][1].net_pnl if self._closed_days else 0)

    def account_figures(self) -> dict[Measure, Decimal]:
        """What alerts on the account watch."""
        funds = self.engine.funds()
        return {
            Measure.TODAY: self._result_today(),
            Measure.EQUITY: funds.equity,
            Measure.AVAILABLE: funds.available,
        }

    def check_loss(self) -> None:
        """Stop opening positions once the day's loss reaches its limit."""
        e = self.engine
        if e.loss_stopped:
            return
        if -self._result_today() >= e.limits.max_daily_loss_usd:
            log.warning("Today's loss reached the limit")
            e.stop_for_loss()
            self.algos.stop_for_loss()

    def watch(self, symbol: str, watched: bool) -> None:
        # Those that have expired leave with the next change. While options still wait
        # for a real price, one that is missing may only be late.
        kept = [
            s for s in self.watchlist
            if s != symbol and (self._awaited or s in self.listed)
        ]  # fmt: skip
        self.watchlist = [*kept, symbol] if watched else kept
        self.store.put("watchlist", json.dumps(self.watchlist))

    def start_over(self, cash: Decimal) -> tuple["Simulation", Path | None]:
        """A new account in the same market, and where the old one was copied to."""
        self.save_market()
        copy = self.store.start_over(Transfer(cash, dates.trade_date()))
        fresh = Simulation(self._seed, self.store)
        fresh.history = self.history
        return fresh, copy

    def about(self, entry: Order | Fill) -> str:
        """What a search looks through, in the words used on screen."""
        i = self.engine.instruments.get(entry.symbol)
        is_fill = isinstance(entry, Fill)
        order = self.engine.orders.get(entry.order_id) if is_fill else entry
        verb = side_label(entry.side, i.asset_class if i else None)
        at = (entry.ts if is_fill else entry.created_at).astimezone()
        parts = [entry.symbol, i.name if i else "", verb, f"{at.day} {at:%b %Y}"]
        if order:
            status = "" if is_fill else order.status.replace("_", " ").replace("CANCELED", "cancelled")
            parts += [order.id, order.algo_id or "", order.type, status, order.note]
        return " ".join(parts)

    def save_market(self) -> None:
        account = self.engine.account(self.engine.position_views())
        self.store.save_day(self.engine.date.isoformat(), account_json.dump_json(account).decode())
        mids = {s: str(mid) for s, mid in self.engine.opening_mids.items()}
        self.store.put("market", self.market.save())
        if self.broker:
            self._save_broker_quotes()
        self.store.put("opening_mids", json.dumps([self.engine.date.isoformat(), mids]))

    def snapshot(self) -> Snapshot:
        e = self.engine
        orders = list(e.orders.values())
        recent = {o.id for o in orders[-HISTORY:]}
        views = e.position_views()
        account = e.account(views)
        closed = e.closed_trades()
        return Snapshot(
            market=[
                MarketRow(
                    q, e.opening_mids[s], s in self.listed, e.analytics.get(s),
                    e.unit_margin(s, 1), e.unit_margin(s, -1),
                )  # fmt: skip
                for s, q in e.quotes.items()
            ],
            orders=[o for o in reversed(orders) if o.id in recent or o.status.is_open],
            fills=e.fills[: -HISTORY - 1 : -1],
            positions=views,
            account=account,
            funds=e.funds(),
            transfers=e.transfers[: -HISTORY - 1 : -1],
            cash_interest=e.cash_interest[: -HISTORY - 1 : -1],
            settlements=e.settlements[: -HISTORY - 1 : -1],
            upcoming=e.upcoming(),
            algos=self.algos.views(HISTORY),
            alerts=self.alerts.alerts[::-1],
            watchlist=self.watchlist,
            rfqs=self.rfqs.recent(),
            limits=e.limits,
            usage=e.risk_usage(),
            stress=[e.stress(name, shock) for name, shock in {**SCENARIOS, **self.scenarios.items}.items()],
            own_scenarios=list(self.scenarios.items),
            closed_trades=closed[: -HISTORY - 1 : -1],
            trade_stats=trade_stats(closed),
            days=self._days(account),
            kill_switch=e.kill_switch,
            loss_stopped=e.loss_stopped,
            now=now(),
            trade_date=e.date,
            listing=self.listing,
            broker=self.broker.status() if self.broker else None,
        )


def create_app(
    seed: int | None = None, store: Store | None = None, broker: AlpacaPaper | None = None
) -> FastAPI:
    simulation = Simulation(seed, store, broker)
    engine = simulation.engine
    changed = asyncio.Condition()

    async def publish() -> None:
        async with changed:
            changed.notify_all()

    async def run_market() -> None:
        for n in itertools.count(1):
            await asyncio.sleep(TICK_SECONDS)
            try:
                simulation.tick()
                if n % SAVE_MARKET_EVERY == 0:
                    simulation.save_market()
            except Exception:
                # Quotes stop updating, so the stale-data check rejects new orders.
                log.exception("Market tick failed")
            await publish()

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        tasks = [asyncio.create_task(run_market())]
        if broker:
            tasks.append(asyncio.create_task(broker.run()))
        yield
        for task in tasks:
            task.cancel()
        # Nothing may report to the engine once the store has closed.
        await asyncio.gather(*tasks, return_exceptions=True)
        simulation.save_market()
        simulation.store.close()

    app = FastAPI(title="Mango EMS", lifespan=lifespan)
    app.add_middleware(LocalOnly)

    @app.get("/api/instruments")
    async def instruments() -> list[Instrument]:
        return list(engine.instruments.values())

    @app.get("/api/snapshot")
    async def snapshot() -> Snapshot:
        return simulation.snapshot()

    @app.get("/api/history")
    async def history(symbol: str, span: Span = Span.HOUR) -> list[tuple[int, float]]:
        return simulation.past_prices(symbol, span)

    @app.get("/api/export/{what}.csv")
    async def export(what: Export) -> Response:
        """The full history, not only what is on screen."""
        match what:
            case Export.POSITIONS:
                body = to_csv(PositionView, engine.position_views())
            case Export.ORDERS:
                hidden = ("client_order_id", "events", "amendment")
                body = to_csv(Order, list(engine.orders.values()), hidden)
            case Export.FILLS:
                body = to_csv(Fill, engine.fills)
            case Export.TRADES:
                body = to_csv(ClosedTrade, engine.closed_trades())
            case Export.EVENTS:
                body = to_csv(Settlement, engine.settlements)
        name = f"mango-{what}-{engine.date}.csv"
        return Response(
            body, media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )  # fmt: skip

    @app.get("/api/find/orders")
    async def find_orders(words: str) -> list[Order]:
        """The latest orders that match every word, from the full history."""
        found = (o for o in reversed(engine.orders.values()) if matches(words, simulation.about(o)))
        return list(itertools.islice(found, HISTORY))

    @app.get("/api/find/fills")
    async def find_fills(words: str) -> list[Fill]:
        found = (f for f in reversed(engine.fills) if matches(words, simulation.about(f)))
        return list(itertools.islice(found, HISTORY))

    @app.get("/statement/{day}", response_class=HTMLResponse)
    async def day_statement(day: date) -> str:
        days = simulation.snapshot().days
        found = next((d for d in days if d.date == day), None)
        if found is None:
            raise HTTPException(404, "There is no record of that day")
        return statement.render(engine, found, simulated=broker is None)

    @app.post("/api/orders")
    async def submit(request: OrderRequest) -> Order:
        try:
            order = simulation.algos.enter(request)
        except AlgoRefused as refused:
            raise HTTPException(409, str(refused)) from None
        except DuplicateOrder:
            raise HTTPException(409, "That client_order_id was used for a different order") from None
        await publish()
        return order

    @app.post("/api/margin-change")
    async def margin_change(trades: list[Trade]) -> Decimal:
        """How much more margin is tied up once these have filled. Negative if less."""
        if not all(t.symbol in engine.analytics for t in trades):
            raise HTTPException(409, "No price for this yet")
        return engine.margin_change([(t.symbol, t.side.sign * t.quantity) for t in trades])

    @app.get("/api/baskets")
    async def baskets() -> list[SavedBasket]:
        return [SavedBasket(name=n, text=t) for n, t in simulation.baskets.items.items()]

    @app.put("/api/baskets", status_code=204)
    async def save_basket(basket: SavedBasket) -> None:
        """Keep a basket to use again. It replaces one with the same name."""
        try:
            simulation.baskets.put(basket.name, basket.text)
        except TooMany as reason:
            raise HTTPException(409, str(reason)) from None

    @app.delete("/api/baskets", status_code=204)
    async def remove_basket(name: str) -> None:
        simulation.baskets.remove(name)

    @app.post("/api/basket/check")
    async def check_basket(requests: Basket) -> list[str | None]:
        """Why each order would be rejected, or null, if they are sent in this order."""
        return engine.why_not_each(requests)

    @app.post("/api/basket")
    async def send_basket(requests: Basket) -> list[Order]:
        """Send every order in turn. One being rejected does not stop the rest."""
        if len({r.client_order_id for r in requests}) < len(requests):
            raise HTTPException(422, "Every order needs its own client_order_id")
        if any(r.exit for r in requests):
            raise HTTPException(422, "Orders in a basket cannot have an exit attached")
        try:
            return [engine.submit(r) for r in requests]
        except DuplicateOrder as duplicate:
            raise HTTPException(409, f"{duplicate} was used for a different order") from None
        finally:
            await publish()

    @app.post("/api/spread")
    async def send_spread(requests: Annotated[list[OrderRequest], Field(min_length=2, max_length=4)]) -> list[Order]:
        """Fill every side at once, or send nothing."""
        if len({r.client_order_id for r in requests}) < len(requests):
            raise HTTPException(422, "Every order needs its own client_order_id")
        if any(r.exit for r in requests):
            raise HTTPException(422, "Orders in a spread cannot have an exit attached")
        try:
            return engine.submit_together(requests)
        except SpreadRefused as refused:
            raise HTTPException(409, f"Nothing was sent: {refused}") from None
        except DuplicateOrder as duplicate:
            raise HTTPException(409, f"{duplicate} was used for a different order") from None
        finally:
            await publish()

    @app.post("/api/orders/{order_id}/cancel")
    async def cancel(order_id: str) -> Order:
        try:
            order = engine.cancel(order_id)
        except UnknownOrder:
            raise HTTPException(404, "Unknown order") from None
        await publish()
        return order

    @app.put("/api/orders/{order_id}/note")
    async def note(order_id: str, body: Note) -> Order:
        try:
            order = engine.set_note(order_id, body.note.strip())
        except UnknownOrder:
            raise HTTPException(404, "Unknown order") from None
        await publish()
        return order

    @app.post("/api/orders/{order_id}/amend")
    async def amend(order_id: str, request: AmendRequest) -> Order:
        try:
            return engine.amend(order_id, request)
        except UnknownOrder:
            raise HTTPException(404, "Unknown order") from None
        except AmendRefused as refused:
            raise HTTPException(409, str(refused)) from None
        finally:
            await publish()

    @app.post("/api/cancel-all", status_code=204)
    async def cancel_all() -> None:
        simulation.algos.cancel_all()  # first, so they do not send any more
        engine.cancel_all()
        await publish()

    @app.post("/api/close-all")
    async def close_all() -> list[str]:
        """Close every position at the market. Returns those that have to stay open."""
        try:
            return simulation.algos.close_all()
        except AlgoRefused as refused:
            raise HTTPException(409, str(refused)) from None
        finally:
            await publish()

    @app.post("/api/algos")
    async def start_algo(request: AlgoRequest) -> Algo:
        try:
            algo = simulation.algos.start(request)
        except AlgoRefused as refused:
            raise HTTPException(409, str(refused)) from None
        except DuplicateOrder:
            raise HTTPException(409, "That client_order_id was used for a different order") from None
        await publish()
        return algo

    @app.put("/api/algos/{algo_id}/exit")
    async def change_exit(algo_id: str, levels: ExitLevels) -> Algo:
        """Move the target or stop of a running exit."""
        try:
            algo = simulation.algos.change_exit(algo_id, levels)
        except UnknownAlgo:
            raise HTTPException(404, "Unknown algorithm") from None
        except AlgoRefused as refused:
            raise HTTPException(409, str(refused)) from None
        await publish()
        return algo

    @app.post("/api/algos/{algo_id}/cancel")
    async def cancel_algo(algo_id: str) -> Algo:
        try:
            algo = simulation.algos.cancel(algo_id)
        except UnknownAlgo:
            raise HTTPException(404, "Unknown algorithm") from None
        await publish()
        return algo

    @app.post("/api/rfqs")
    async def ask_dealers(request: RfqRequest) -> Rfq:
        try:
            rfq = simulation.rfqs.ask(request)
        except RfqRefused as refused:
            raise HTTPException(409, str(refused)) from None
        await publish()
        return rfq

    @app.post("/api/rfqs/{rfq_id}/accept")
    async def accept_quote(rfq_id: str, body: AcceptQuote) -> Order:
        try:
            order = simulation.rfqs.accept(rfq_id, body.dealer)
        except UnknownRfq:
            raise HTTPException(404, "Unknown request") from None
        except RfqRefused as refused:
            raise HTTPException(409, str(refused)) from None
        await publish()
        return order

    @app.post("/api/rfqs/{rfq_id}/cancel", status_code=204)
    async def cancel_rfq(rfq_id: str) -> None:
        try:
            simulation.rfqs.cancel(rfq_id)
        except UnknownRfq:
            raise HTTPException(404, "Unknown request") from None
        await publish()

    @app.post("/api/alerts")
    async def add_alert(request: AlertRequest) -> Alert:
        try:
            alert = simulation.alerts.add(
                request, engine.quotes, engine.instruments.get(request.symbol),
                simulation.account_figures() if request.measure else {},
            )
        except AlertRefused as refused:
            raise HTTPException(409, str(refused)) from None
        await publish()
        return alert

    @app.delete("/api/alerts/{alert_id}", status_code=204)
    async def remove_alert(alert_id: int) -> None:
        simulation.alerts.remove(alert_id)
        await publish()

    @app.put("/api/watchlist", status_code=204)
    async def watch(body: Watch) -> None:
        if body.watched and body.symbol not in simulation.listed:
            raise HTTPException(404, "That is not listed")
        simulation.watch(body.symbol, body.watched)
        await publish()

    @app.post("/api/transfers")
    async def transfer(request: TransferRequest) -> Transfer:
        try:
            entry = engine.transfer(request.amount)
        except TransferRefused as refused:
            raise HTTPException(409, str(refused)) from None
        await publish()
        return entry

    @app.get("/api/trade-groups")
    async def trade_groups() -> list[TradeGroup]:
        """How closed trades have done by product, direction and holding time."""
        return breakdown(engine.closed_trades(), engine.instruments)

    @app.get("/api/costs")
    async def costs() -> list[CostGroup]:
        """What trading has cost, in all, by how orders were sent and by product."""
        return engine.costs()

    @app.get("/api/backups")
    async def backups() -> Backups | None:
        """The daily copies of the account, or null if nothing is saved to a file."""
        store = simulation.store
        if not store.path:
            return None
        return Backups(str(store.backup_folder.resolve()), [p.name for p in reversed(store.backups())])

    @app.post("/api/start-over")
    async def start_over(body: NewAccount) -> str | None:
        """Begin again with a new account. Returns the file that keeps the old one."""
        nonlocal simulation, engine
        if broker:
            raise HTTPException(409, "This only works for the simulated market")
        try:
            simulation, copy = simulation.start_over(body.cash)
        except sqlite3.Error as error:
            log.exception("Could not start over")
            raise HTTPException(500, f"Nothing was changed: {error}") from None
        engine = simulation.engine
        await publish()
        return str(copy) if copy else None

    @app.put("/api/risk-limits", status_code=204)
    async def risk_limits(limits: RiskLimits) -> None:
        engine.set_limits(limits)
        simulation.check_loss()
        await publish()

    @app.get("/api/value-at-risk")
    async def value_at_risk() -> ValueAtRisk:
        return engine.value_at_risk()

    @app.get("/api/what-if")
    async def what_if(
        stock: str, on: date, volatility: Annotated[float, Query(ge=-100, le=300)] = 0
    ) -> WhatIf:
        """What all shares and options on a stock would make from here, by its price."""
        if (found := engine.what_if(stock, on, volatility)) is None:
            raise HTTPException(404, f"You hold nothing on {stock}, or it has no price")
        return found

    @app.post("/api/stress")
    async def custom_stress(shock: Shock) -> StressResult:
        return engine.stress("Custom", shock)

    @app.put("/api/scenarios", status_code=204)
    async def save_scenario(scenario: SavedScenario) -> None:
        """Keep a stress test among the others. It replaces one with the same name."""
        if scenario.name in SCENARIOS:
            raise HTTPException(409, "That name is taken by one of Mango's own")
        try:
            simulation.scenarios.put(scenario.name, scenario.shock)
        except TooMany as reason:
            raise HTTPException(409, str(reason)) from None
        await publish()

    @app.delete("/api/scenarios", status_code=204)
    async def remove_scenario(name: str) -> None:
        simulation.scenarios.remove(name)
        await publish()

    @app.post("/api/kill-switch", status_code=204)
    async def kill_switch(body: KillSwitch) -> None:
        engine.set_kill_switch(body.engaged)
        await publish()

    @app.websocket("/ws")
    async def stream(socket: WebSocket) -> None:
        await socket.accept()
        with contextlib.suppress(WebSocketDisconnect):
            while True:
                await socket.send_bytes(snapshot_json.dump_json(simulation.snapshot()))
                async with changed:
                    await changed.wait()

    if FRONTEND.is_dir():
        app.mount("/", StaticFiles(directory=FRONTEND, html=True))
    return app
