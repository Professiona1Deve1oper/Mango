"""Alpaca's paper-trading account: simulated money, real prices.

Covers US stocks and options. The rest stay on Mango's own simulated market.
"""

import asyncio
import contextlib
import itertools
import logging
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

import httpx

from ..domain import ZERO, AssetClass, Quote
from .client import DATA, PAPER, AlpacaClient, AlpacaError
from .symbols import is_option, to_alpaca
from .venue import AlpacaVenue

log = logging.getLogger(__name__)

POLL_SECONDS = 1
CHECK_SECONDS = 15
SLOWEST_RETRY = 30
OPTIONS_PER_REQUEST = 100  # Alpaca's limit

# The feeds a free account may use: one exchange's prices for stocks, and
# approximate prices for options.
STOCK_FEED = "iex"
OPTION_FEED = "indicative"


@dataclass(frozen=True)
class Difference:
    """A position that Mango and Alpaca disagree on."""

    symbol: str
    mango: Decimal
    broker: Decimal


@dataclass(frozen=True)
class BrokerStatus:
    name: str
    products: list[AssetClass]
    connected: bool
    problem: str | None
    market_open: bool | None = None  # None until Alpaca has answered
    next_open: datetime | None = None
    cash: Decimal | None = None
    buying_power: Decimal | None = None
    differences: list[Difference] = field(default_factory=list)


class AlpacaPaper:
    products = (AssetClass.EQUITY, AssetClass.OPTION)

    def __init__(self, key: str, secret: str, transport: httpx.AsyncBaseTransport | None = None):
        """`transport` lets tests stand in for Alpaca."""
        self._client = AlpacaClient(key, secret, transport)
        self.venue = AlpacaVenue(self._client)
        self.wanted: set[str] = set()  # what to fetch prices for
        self._held: Callable[[], Mapping[str, Decimal]] = dict
        self._quotes: dict[str, Quote] = {}
        self._problems: dict[str, str] = {}
        self._clock: dict = {}
        self._account: dict = {}
        self._suspects: dict[str, Difference] = {}
        self._differences: list[Difference] = []

    def attach(self, tag: str, held: Callable[[], Mapping[str, Decimal]]) -> None:
        """`tag` marks this database's orders at Alpaca. `held` gives Mango's positions."""
        self.venue.tag = tag
        self._held = held

    async def run(self) -> None:
        """Keep in touch with Alpaca until cancelled."""
        try:
            self.venue.start()
            async with asyncio.TaskGroup() as group:
                group.create_task(self._repeat("orders", self.venue.poll, POLL_SECONDS))
                group.create_task(self._repeat("prices", self.poll_quotes, POLL_SECONDS))
                group.create_task(self._repeat("account", self.check_account, CHECK_SECONDS))
        finally:
            await self.venue.stop()
            await self._client.close()

    async def _repeat(self, what: str, job: Callable[[], Awaitable[None]], every: float) -> None:
        failures = 0
        while True:
            try:
                await job()
            except AlpacaError as error:
                failures += 1
                if self._problems.get(what) != str(error):
                    log.warning("Alpaca %s: %s", what, error)
                self._problems[what] = str(error)
            except Exception:
                failures += 1
                self._problems[what] = f"Could not read Alpaca's {what}; see the server log"
                log.exception("Alpaca %s failed", what)
            else:
                failures = 0
                self._problems.pop(what, None)
            await asyncio.sleep(min(every * 2 ** min(failures, 5), max(every, SLOWEST_RETRY)))

    # --- Prices ---

    async def poll_quotes(self) -> None:
        stocks = sorted(s for s in self.wanted if not is_option(s))
        options = sorted(s for s in self.wanted if is_option(s))
        if stocks:
            await self._fetch_quotes("/v2/stocks/quotes/latest", STOCK_FEED, stocks)
        for batch in itertools.batched(options, OPTIONS_PER_REQUEST):
            await self._fetch_quotes("/v1beta1/options/quotes/latest", OPTION_FEED, batch)

    async def _fetch_quotes(self, path: str, feed: str, symbols: Iterable[str]) -> None:
        names = {to_alpaca(s): s for s in symbols}
        params = {"symbols": ",".join(names), "feed": feed}
        body = await self._client.request("GET", DATA, path, params=params)
        for name, q in (body.get("quotes") or {}).items():
            symbol = names.get(name)
            bid, ask = Decimal(q["bp"]), Decimal(q["ap"])
            # Zero means nobody is quoting. An option may have no bid, being
            # nearly worthless, but without the rest there is no price.
            if symbol and ask > 0 and (bid > 0 or is_option(symbol)):
                self._quotes[symbol] = Quote(
                    symbol, bid, ask, Decimal(q["bs"]), Decimal(q["as"])
                )

    def take_quotes(self) -> list[Quote]:
        """Prices that arrived since the last call."""
        quotes, self._quotes = self._quotes, {}
        return list(quotes.values())

    # --- The account ---

    async def check_account(self) -> None:
        self._clock = await self._client.request("GET", PAPER, "/v2/clock", routine=True)
        self._account = await self._client.request("GET", PAPER, "/v2/account", routine=True)
        self._compare(await self._client.request("GET", PAPER, "/v2/positions", routine=True))

    def _compare(self, positions: list[dict]) -> None:
        broker = {
            p["symbol"]: abs(Decimal(p["qty"])) * (-1 if p["side"] == "short" else 1)
            for p in positions
        }
        mango = {to_alpaca(s): (s, q) for s, q in self._held().items() if q}
        found = {}
        for name in broker.keys() | mango.keys():
            symbol, ours = mango.get(name, (name, ZERO))
            if ours != (theirs := broker.get(name, ZERO)):
                found[name] = Difference(symbol, ours, theirs)
        # A fill may be on its way to one side, so wait for a second look.
        self._differences = [d for n, d in sorted(found.items()) if self._suspects.get(n) == d]
        self._suspects = found

    def status(self) -> BrokerStatus:
        problem = next(iter(self._problems.values()), None)
        if not problem and self._account.get("trading_blocked"):
            problem = "Alpaca has blocked trading on this account"

        def amount(name: str) -> Decimal | None:
            with contextlib.suppress(KeyError, TypeError, ArithmeticError):
                return Decimal(self._account[name])
            return None

        next_open = self._clock.get("next_open")
        return BrokerStatus(
            name=self.venue.name,
            products=list(self.products),
            connected=bool(self._account) and not problem,
            problem=problem,
            market_open=self._clock.get("is_open"),
            next_open=datetime.fromisoformat(next_open) if next_open else None,
            cash=amount("cash"),
            buying_power=amount("buying_power"),
            differences=self._differences,
        )
