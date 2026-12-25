"""Price alerts: a note when an instrument reaches a level."""

import itertools
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, TypeAdapter

from .domain import Amount, Instrument, Quote, now
from .store import Store

KEPT = 50  # alerts that have gone off, for the record


class AlertRequest(BaseModel):
    symbol: str
    price: Amount


@dataclass(frozen=True)
class Alert:
    id: int
    symbol: str
    price: Decimal
    rising: bool  # goes off when the mid price rises to the level, or falls to it
    created_at: datetime
    reached_at: datetime | None = None


class AlertRefused(Exception):
    pass


_alerts = TypeAdapter(list[Alert])


class AlertBook:
    def __init__(self, store: Store):
        self._store = store
        saved = store.get("alerts")
        self.alerts: list[Alert] = _alerts.validate_json(saved) if saved else []
        self._ids = itertools.count(max((a.id for a in self.alerts), default=0) + 1)

    def add(
        self, request: AlertRequest, quotes: Mapping[str, Quote], instrument: Instrument | None = None
    ) -> Alert:
        quote = quotes.get(request.symbol)
        if quote is None:
            raise AlertRefused("No market data")
        if request.price == quote.mid:
            raise AlertRefused("The price is already there")
        alert = Alert(
            next(self._ids), request.symbol, request.price, request.price > quote.mid, now()
        )
        if instrument:
            # It may be off the list by the next start, and still need prices.
            self._store.write(instruments=[instrument])
        self._save([*self.alerts, alert])
        return alert

    def waiting_for(self) -> set[str]:
        return {a.symbol for a in self.alerts if not a.reached_at}

    def drop(self, is_closed: Callable[[str], bool]) -> None:
        """Forget alerts that can no longer go off."""
        kept = [a for a in self.alerts if a.reached_at or not is_closed(a.symbol)]
        if kept != self.alerts:
            self._save(kept)

    def remove(self, id: int) -> None:
        """Removing one that is already gone is fine."""
        self._save([a for a in self.alerts if a.id != id])

    def tick(self, quotes: Mapping[str, Quote]) -> None:
        checked = [self._check(a, quotes) for a in self.alerts]
        if checked != self.alerts:
            self._save(checked)

    @staticmethod
    def _check(alert: Alert, quotes: Mapping[str, Quote]) -> Alert:
        quote = quotes.get(alert.symbol)
        if alert.reached_at or quote is None:
            return alert
        there = quote.mid >= alert.price if alert.rising else quote.mid <= alert.price
        return replace(alert, reached_at=now()) if there else alert

    def _save(self, alerts: list[Alert]) -> None:
        done = [a.id for a in alerts if a.reached_at]
        dropped = set(done[:-KEPT])
        self.alerts = [a for a in alerts if a.id not in dropped]
        self._store.put("alerts", _alerts.dump_json(self.alerts).decode())
