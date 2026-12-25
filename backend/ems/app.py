"""HTTP and WebSocket API, and the wiring for the simulated market."""

import asyncio
import contextlib
import itertools
import logging
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, TypeAdapter

from .analytics import Analytics
from .dates import trade_date
from .domain import AssetClass, Fill, Instrument, Order, OrderRequest, Quote
from .engine import Account, DuplicateOrder, Engine, PositionView, UnknownOrder
from .instruments import build_catalog
from .market_data import SimulatedMarket
from .store import Store
from .venues.simulated import SimulatedVenue

log = logging.getLogger(__name__)

TICK_SECONDS = 0.5
SAVE_MARKET_EVERY = 10  # ticks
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


@dataclass(frozen=True)
class Snapshot:
    market: list[MarketRow]
    orders: list[Order]
    fills: list[Fill]
    positions: list[PositionView]
    account: Account
    kill_switch: bool


class KillSwitch(BaseModel):
    engaged: bool


snapshot_json = TypeAdapter(Snapshot)


class Simulation:
    """An engine connected to a simulated market."""

    def __init__(self, seed: int | None = None, store: Store | None = None):
        self.store = store or Store()
        self.listed = build_catalog(trade_date())
        self.venues = {
            asset: SimulatedVenue(
                f"SIM-{asset}", lambda qty, rate=COMMISSIONS.get(asset, Decimal(0)): qty * rate
            )
            for asset in AssetClass
        }
        self.engine = Engine(self.listed, self.venues, store=self.store)
        self.market = SimulatedMarket(seed)
        if saved := self.store.get("market"):
            self.market.restore(saved)
        self.tick()
        self.engine.resume()

    def tick(self) -> None:
        instruments = self.engine.instruments
        quoted = self.listed.keys() | self.engine.held()
        # An option on a stock that is no longer listed still needs its price.
        quoted |= {u for s in quoted if (u := instruments[s].underlying)}
        # Catalogue order, so the screen does not shuffle.
        quotes = self.market.tick(i for s, i in instruments.items() if s in quoted)
        self.engine.on_quotes(quotes)
        for quote in quotes:
            self.venues[instruments[quote.symbol].asset_class].on_quote(quote)

    def save_market(self) -> None:
        self.store.put("market", self.market.save())

    def snapshot(self) -> Snapshot:
        e = self.engine
        orders = list(e.orders.values())
        recent = {o.id for o in orders[-HISTORY:]}
        views = e.position_views()
        return Snapshot(
            market=[
                MarketRow(q, e.opening_mids[s], s in self.listed, e.analytics.get(s))
                for s, q in e.quotes.items()
            ],
            orders=[o for o in reversed(orders) if o.id in recent or o.status.is_open],
            fills=e.fills[: -HISTORY - 1 : -1],
            positions=views,
            account=e.account(views),
            kill_switch=e.kill_switch,
        )


def create_app(seed: int | None = None, store: Store | None = None) -> FastAPI:
    simulation = Simulation(seed, store)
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
        task = asyncio.create_task(run_market())
        yield
        task.cancel()
        simulation.save_market()
        simulation.store.close()

    app = FastAPI(title="Mango EMS", lifespan=lifespan)

    @app.get("/api/instruments")
    async def instruments() -> list[Instrument]:
        return list(engine.instruments.values())

    @app.get("/api/snapshot")
    async def snapshot() -> Snapshot:
        return simulation.snapshot()

    @app.post("/api/orders")
    async def submit(request: OrderRequest) -> Order:
        try:
            order = engine.submit(request)
        except DuplicateOrder:
            raise HTTPException(409, "That client_order_id was used for a different order") from None
        await publish()
        return order

    @app.post("/api/orders/{order_id}/cancel")
    async def cancel(order_id: str) -> Order:
        try:
            order = engine.cancel(order_id)
        except UnknownOrder:
            raise HTTPException(404, "Unknown order") from None
        await publish()
        return order

    @app.post("/api/cancel-all", status_code=204)
    async def cancel_all() -> None:
        engine.cancel_all()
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
