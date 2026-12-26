"""Alerts: a note when the price of an instrument, or a figure of the account, reaches a level."""

import itertools
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Self

from pydantic import BaseModel, Field, TypeAdapter, model_validator

from .domain import Amount, Instrument, Quote, now
from .store import Store

KEPT = 50  # alerts that have gone off, for the record


class Measure(StrEnum):
    """Figures of the account, in USD."""

    TODAY = "TODAY"  # the day's result
    EQUITY = "EQUITY"
    AVAILABLE = "AVAILABLE"  # equity free for new positions


class AlertRequest(BaseModel):
    """For a price, or for a figure of the account."""

    symbol: str = ""
    price: Amount | None = None
    measure: Measure | None = None
    amount: Annotated[Decimal, Field(max_digits=16, decimal_places=2)] | None = None

    @model_validator(mode="after")
    def _one_kind(self) -> Self:
        for_price = bool(self.symbol), self.price is not None
        for_account = self.measure is not None, self.amount is not None
        if (*for_price, *for_account) not in ((True, True, False, False), (False, False, True, True)):
            raise ValueError("Give an instrument and a price, or a measure and an amount")
        return self


@dataclass(frozen=True)
class Alert:
    id: int
    symbol: str  # empty if it is about the account
    price: Decimal  # or the amount, if it is about the account
    rising: bool  # goes off when the mid price rises to the level, or falls to it
    created_at: datetime
    reached_at: datetime | None = None
    measure: Measure | None = None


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
        self,
        request: AlertRequest,
        quotes: Mapping[str, Quote],
        instrument: Instrument | None = None,
        account: Mapping[Measure, Decimal] = MappingProxyType({}),
    ) -> Alert:
        if request.measure:
            level, at = request.amount, account[request.measure]
        elif quote := quotes.get(request.symbol):
            level, at = request.price, quote.mid
        else:
            raise AlertRefused("No market data")
        if level == at:
            raise AlertRefused(f"The {'amount' if request.measure else 'price'} is already there")
        alert = Alert(
            next(self._ids), request.symbol, level, level > at, now(), measure=request.measure
        )
        if instrument:
            # It may be off the list by the next start, and still need prices.
            self._store.write(instruments=[instrument])
        self._save([*self.alerts, alert])
        return alert

    def waiting_for(self) -> set[str]:
        return {a.symbol for a in self.alerts if a.symbol and not a.reached_at}

    @property
    def watches_account(self) -> bool:
        return any(a.measure and not a.reached_at for a in self.alerts)

    def drop(self, is_closed: Callable[[str], bool]) -> None:
        """Forget alerts that can no longer go off."""
        kept = [a for a in self.alerts if a.reached_at or a.measure or not is_closed(a.symbol)]
        if kept != self.alerts:
            self._save(kept)

    def remove(self, id: int) -> None:
        """Removing one that is already gone is fine."""
        self._save([a for a in self.alerts if a.id != id])

    def tick(
        self,
        quotes: Mapping[str, Quote],
        account: Mapping[Measure, Decimal] = MappingProxyType({}),
    ) -> None:
        def level_of(alert: Alert) -> Decimal | None:
            if alert.measure:
                return account.get(alert.measure)
            quote = quotes.get(alert.symbol)
            return quote and quote.mid

        checked = [self._check(a, level_of(a)) for a in self.alerts]
        if checked != self.alerts:
            self._save(checked)

    @staticmethod
    def _check(alert: Alert, at: Decimal | None) -> Alert:
        if alert.reached_at or at is None:
            return alert
        there = at >= alert.price if alert.rising else at <= alert.price
        return replace(alert, reached_at=now()) if there else alert

    def _save(self, alerts: list[Alert]) -> None:
        done = [a.id for a in alerts if a.reached_at]
        dropped = set(done[:-KEPT])
        self.alerts = [a for a in alerts if a.id not in dropped]
        self._store.put("alerts", _alerts.dump_json(self.alerts).decode())
