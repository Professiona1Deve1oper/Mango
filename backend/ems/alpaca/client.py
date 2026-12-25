"""HTTP requests to Alpaca, with failures sorted by what they mean for an order."""

import asyncio
import json
import time
from collections import defaultdict, deque
from decimal import Decimal
from typing import Any

import httpx

# Fixed on purpose: real orders go to a different address, which appears nowhere
# in Mango, so nothing here can send one.
PAPER = "https://paper-api.alpaca.markets"
DATA = "https://data.alpaca.markets"

# Alpaca allows 200 a minute at each address. Routine checks leave room for orders.
REQUESTS_PER_MINUTE = 180
ROUTINE_PER_MINUTE = 130
TIMEOUT = 10
BUSY_WAIT = 5
BUSY_TRIES = 5


class AlpacaError(Exception):
    """The message is fit to show on screen."""


class NotSent(AlpacaError):
    """Alpaca certainly did not act on the request."""


class Unanswered(AlpacaError):
    """Alpaca may or may not have acted on the request."""


class Refused(AlpacaError):
    """Alpaca answered no."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class AlpacaClient:
    def __init__(self, key: str, secret: str, transport: httpx.AsyncBaseTransport | None = None):
        self._http = httpx.AsyncClient(
            headers={"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret},
            timeout=TIMEOUT,
            transport=transport,
        )
        self._sent: defaultdict[str, deque[float]] = defaultdict(deque)

    async def close(self) -> None:
        await self._http.aclose()

    async def request(
        self, method: str, base: str, path: str, routine: bool = False, **options: Any
    ) -> Any:
        for _ in range(BUSY_TRIES):
            await self._wait_for_turn(base, ROUTINE_PER_MINUTE if routine else REQUESTS_PER_MINUTE)
            try:
                response = await self._http.request(method, base + path, **options)
            except (
                httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout, httpx.ProxyError,
            ) as error:  # fmt: skip
                raise NotSent("Could not reach Alpaca") from error
            except httpx.TransportError as error:
                raise Unanswered("Alpaca did not answer") from error
            if response.status_code != 429:
                return self._read(response)
            await asyncio.sleep(BUSY_WAIT)
        raise NotSent("Alpaca is limiting how often Mango may ask")

    async def _wait_for_turn(self, base: str, limit: int) -> None:
        sent = self._sent[base]
        while True:
            now = time.monotonic()
            while sent and sent[0] <= now - 60:
                sent.popleft()
            if len(sent) < limit:
                sent.append(now)
                return
            await asyncio.sleep(sent[len(sent) - limit] + 60 - now)

    @staticmethod
    def _read(response: httpx.Response) -> Any:
        status = response.status_code
        if status >= 500:
            raise Unanswered(f"Alpaca answered with error {status}")
        try:
            # Prices are written as numbers. Keep their digits exactly.
            body = json.loads(response.content, parse_float=Decimal) if response.content else None
        except ValueError:
            body = None
            if response.is_success:
                raise Unanswered("Alpaca's answer could not be read") from None
        if response.is_success:
            return body
        if status == 401:
            raise Refused(status, "Alpaca did not accept the keys. Use those of a paper account")
        message = body.get("message") if isinstance(body, dict) else None
        raise Refused(
            status, f"Alpaca: {message}" if message else f"Alpaca answered with error {status}"
        )
