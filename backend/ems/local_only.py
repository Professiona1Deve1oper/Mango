"""Keeps other websites out.

The server has no login and listens on this machine only, but any page open in
the same browser can still send requests to it. This refuses requests that came
from a different site, and host names that are not this machine.
"""

from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send
from starlette.websockets import WebSocketClose

LOCAL_NAMES = {"127.0.0.1", "localhost", "[::1]"}


class LocalOnly:
    def __init__(self, app: ASGIApp):
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan" or self._allowed(Headers(scope=scope)):
            await self._app(scope, receive, send)
        elif scope["type"] == "websocket":
            await WebSocketClose(1008)(scope, receive, send)
        else:
            await PlainTextResponse("Not allowed from another site", 403)(scope, receive, send)

    @staticmethod
    def _allowed(headers: Headers) -> bool:
        host = headers.get("host", "")
        name = host.rsplit(":", 1)[0] if not host.endswith("]") else host
        if name.lower() not in LOCAL_NAMES:
            return False
        origin = headers.get("origin")  # only browsers send one
        return origin is None or urlsplit(origin).netloc.lower() == host.lower()
