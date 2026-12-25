"""A stand-in for Alpaca's paper API, built from its published specification."""

import itertools
import json
from datetime import UTC, datetime
from decimal import Decimal as D
from urllib.parse import unquote

import httpx

FINAL = ("filled", "canceled", "expired", "rejected")


class FakeAlpaca(httpx.AsyncBaseTransport):
    def __init__(self, stocks=None, fills=True):
        # Symbol to (bid, ask). Options are quoted when asked about.
        self.stocks = stocks or {"AAPL": ("270.10", "270.12"), "MSFT": ("500.00", "500.05"),
                                 "SPY": ("690.00", "690.02"), "NVDA": ("180.00", "180.02"),
                                 "TSLA": ("400.00", "400.10"), "QQQ": ("610.00", "610.02")}  # fmt: skip
        self.options = {}
        self.fills = fills  # whether orders that can trade do so at once
        self.orders = {}
        self.positions = {}
        self.down = False
        # What to do with each new order: "before" loses it, "after" acts on it but
        # loses the answer, and "late" also acts on it only some time later.
        self.lose = []
        self.late = []
        self.busy = 0  # answer this many requests with "too many"
        self.refuse = None  # refuse new orders with this message
        self.slow_cancel = False  # leave cancels pending
        self.keys_ok = True
        self.requests = []
        self._ids = itertools.count(1)

    async def handle_async_request(self, request):
        path, params = request.url.path, request.url.params
        self.requests.append((request.method, str(request.url)))
        if self.down:
            raise httpx.ConnectError("down")
        if self.busy:
            self.busy -= 1
            return self._answer(429, {"message": "too many requests."})
        if not self.keys_ok or not request.headers.get("APCA-API-KEY-ID"):
            return self._answer(401, {"message": "unauthorized."})
        if request.url.host == "data.alpaca.markets":
            return self._quotes(path, params)
        assert request.url.host == "paper-api.alpaca.markets"
        match request.method, path:
            case "POST", "/v2/orders":
                fate = self.lose.pop(0) if self.lose else None
                if fate == "before":
                    raise httpx.ReadTimeout("lost")
                if fate == "late":
                    self.late.append([3, json.loads(request.content)])
                    raise httpx.ReadTimeout("lost")
                answer = self._place(json.loads(request.content))
                if fate == "after":
                    raise httpx.ReadTimeout("lost")
                return answer
            case "GET", "/v2/orders":
                assert params["status"] == "open"
                return self._answer(
                    200, [o for o in self.orders.values() if o["status"] not in FINAL]
                )
            case "GET", "/v2/orders:by_client_order_id":
                for waiting in list(self.late):
                    waiting[0] -= 1
                    if waiting[0] == 0:
                        self._place(waiting[1])
                        self.late.remove(waiting)
                found = self.by_client_id(params["client_order_id"])
                return self._answer(200, found) if found else self._missing()
            case "GET", "/v2/clock":
                return self._answer(200, {
                    "timestamp": "2026-12-23T10:00:00-05:00", "is_open": True,
                    "next_open": "2026-12-24T09:30:00-05:00",
                    "next_close": "2026-12-23T16:00:00-05:00",
                })  # fmt: skip
            case "GET", "/v2/account":
                return self._answer(200, {
                    "cash": "100000", "buying_power": "200000", "trading_blocked": False,
                })  # fmt: skip
            case "GET", "/v2/positions":
                return self._answer(200, [
                    {"symbol": s, "qty": f"{q:f}", "side": "long" if q > 0 else "short"}
                    for s, q in self.positions.items() if q
                ])  # fmt: skip
        order = self.orders.get(unquote(path).removeprefix("/v2/orders/"))
        if order is None:
            return self._missing()
        if request.method == "DELETE":
            if order["status"] in FINAL:
                return self._answer(422, {"message": f"order is already in {order['status']} state"})
            order["status"] = "pending_cancel" if self.slow_cancel else "canceled"
            return httpx.Response(204)
        return self._answer(200, order)

    @staticmethod
    def _answer(status, body):
        return httpx.Response(status, json=body)

    def _missing(self):
        return self._answer(404, {"code": 40410000, "message": "order not found"})

    def _quotes(self, path, params):
        if path == "/v2/stocks/quotes/latest":
            assert params["feed"] == "iex"
            prices = self.stocks
        else:
            assert (path, params["feed"]) == ("/v1beta1/options/quotes/latest", "indicative")
            asked = params["symbols"].split(",")
            assert len(asked) <= 100
            prices = {s: ("5.00", "5.10") for s in asked} | self.options
        # Prices are JSON numbers, not strings.
        quotes = ",".join(
            f'"{s}":{{"bp":{prices[s][0]},"ap":{prices[s][1]},"bs":100,"as":200,"t":""}}'
            for s in params["symbols"].split(",") if s in prices
        )
        return httpx.Response(200, content=f'{{"quotes":{{{quotes}}}}}')

    def by_client_id(self, id):
        return next((o for o in self.orders.values() if o["client_order_id"] == id), None)

    def _place(self, body):
        if self.refuse:
            return self._answer(403, {"code": 40310000, "message": self.refuse})
        option = len(body["symbol"]) > 10
        if option and body["time_in_force"] not in ("day", "gtc"):
            return self._answer(422, {"message": "invalid time in force for options"})
        if self.by_client_id(body["client_order_id"]):
            return self._answer(422, {"message": "client_order_id must be unique"})
        order = {
            "id": f"alpaca-{next(self._ids)}", "status": "new", "filled_qty": "0",
            "filled_avg_price": None, "limit_price": None, "stop_price": None,
            "submitted_at": datetime.now(UTC).isoformat(), **body,
        }  # fmt: skip
        self.orders[order["id"]] = order
        if self.fills and body["type"] != "stop":
            bid, ask = map(D, self.stocks.get(body["symbol"], ("5.00", "5.10")))
            buy = body["side"] == "buy"
            limit, touch = order["limit_price"], ask if buy else bid
            if limit is None or (D(limit) >= touch if buy else D(limit) <= touch):
                self.fill(order, order["qty"], touch)
        if body["time_in_force"] in ("ioc", "fok") and order["status"] == "new":
            order["status"] = "canceled"
        return self._answer(200, dict(order))

    @property
    def last(self):
        return list(self.orders.values())[-1]

    def fill(self, order, quantity, price):
        quantity, price, before = D(quantity), D(price), D(order["filled_qty"])
        total = before + quantity
        spent = before * D(order["filled_avg_price"] or 0) + quantity * price
        order["filled_qty"] = f"{total:f}"
        order["filled_avg_price"] = f"{round(spent / total, 7):f}"
        order["status"] = "filled" if total >= D(order["qty"]) else "partially_filled"
        sign = 1 if order["side"] == "buy" else -1
        self.positions[order["symbol"]] = (
            self.positions.get(order["symbol"], D(0)) + quantity * sign
        )
