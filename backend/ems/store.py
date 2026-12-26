"""Durable state in SQLite.

Positions are not stored. They are rebuilt by replaying the ledger, so they can
never disagree with the fills behind them.
"""

import glob
import logging
import os
import sqlite3
from collections.abc import Iterable, Mapping
from datetime import date
from pathlib import Path

from pydantic import TypeAdapter

from .domain import (
    CashInterest,
    Fill,
    Instrument,
    Order,
    OrderRequest,
    Settlement,
    Transfer,
    now,
)

log = logging.getLogger(__name__)

BACKUPS_KEPT = 7

Entry = Fill | Settlement | Transfer | CashInterest

_order = TypeAdapter(Order)
_instrument = TypeAdapter(Instrument)
_ledger_kinds = {
    Fill: "fill",
    Settlement: "settlement",
    Transfer: "transfer",
    CashInterest: "interest",
}
_ledger_types = {kind: TypeAdapter(type) for type, kind in _ledger_kinds.items()}

SCHEMA = """
CREATE TABLE IF NOT EXISTS instruments (symbol TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY, request TEXT NOT NULL, body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ledger (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, body TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS algos (id TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS days (date TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS prices (
    symbol TEXT, at INTEGER, mid REAL, PRIMARY KEY (symbol, at)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, body TEXT NOT NULL);
"""


class Store:
    def __init__(self, path: Path | None = None):
        """Without a path, state lives in memory only."""
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        # One connection, used only from the event loop thread. Tests create the
        # app on one thread and run it on another, hence check_same_thread.
        self._db = sqlite3.connect(
            path or ":memory:", isolation_level=None, check_same_thread=False, timeout=1
        )
        self._db.execute("PRAGMA journal_mode = WAL")
        # Refuse to share: two servers on one file would overwrite each other.
        self._db.execute("PRAGMA locking_mode = EXCLUSIVE")
        self._db.execute("BEGIN EXCLUSIVE")
        self._db.execute("COMMIT")
        self._db.executescript(SCHEMA)

    def write(
        self,
        orders: Iterable[tuple[Order, OrderRequest]] = (),
        ledger: Iterable[Entry] = (),
        instruments: Iterable[Instrument] = (),
        settings: Mapping[str, str] | None = None,
    ) -> None:
        """Save everything, or nothing if any part fails."""
        self._db.execute("BEGIN IMMEDIATE")
        try:
            self._db.executemany(
                "INSERT OR REPLACE INTO instruments VALUES (?, ?)",
                [(i.symbol, _instrument.dump_json(i).decode()) for i in instruments],
            )
            self._db.executemany(
                "INSERT INTO orders VALUES (?, ?, ?)"
                " ON CONFLICT (id) DO UPDATE SET body = excluded.body",
                [(o.id, r.model_dump_json(), _order.dump_json(o).decode()) for o, r in orders],
            )
            self._db.executemany(
                "INSERT INTO ledger (kind, body) VALUES (?, ?)",
                [
                    ((kind := _ledger_kinds[type(e)]), _ledger_types[kind].dump_json(e).decode())
                    for e in ledger
                ],
            )
            for name, body in (settings or {}).items():
                self.put(name, body)
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        self._db.execute("COMMIT")

    def instruments(self) -> list[Instrument]:
        rows = self._db.execute("SELECT body FROM instruments")
        return [_instrument.validate_json(body) for (body,) in rows]

    def orders(self) -> list[tuple[Order, OrderRequest]]:
        rows = self._db.execute("SELECT body, request FROM orders ORDER BY rowid")
        return [
            (_order.validate_json(body), OrderRequest.model_validate_json(request))
            for body, request in rows
        ]

    def ledger(self) -> list[Entry]:
        rows = self._db.execute("SELECT kind, body FROM ledger ORDER BY seq")
        return [_ledger_types[kind].validate_json(body) for kind, body in rows]

    def algos(self) -> list[str]:
        return [body for (body,) in self._db.execute("SELECT body FROM algos ORDER BY id")]

    def save_algo(self, id: str, body: str) -> None:
        self._db.execute("INSERT OR REPLACE INTO algos VALUES (?, ?)", (id, body))

    def days(self, last: int) -> list[tuple[str, str]]:
        """The most recent days on record, oldest first."""
        rows = self._db.execute("SELECT date, body FROM days ORDER BY date DESC LIMIT ?", (last,))
        return rows.fetchall()[::-1]

    def save_day(self, date: str, body: str) -> None:
        self._db.execute("INSERT OR REPLACE INTO days VALUES (?, ?)", (date, body))

    def save_prices(self, at: int, mids: Mapping[str, float], forget_before: int) -> None:
        """Past mid prices for the chart. Times are in milliseconds."""
        self._db.execute("BEGIN IMMEDIATE")
        self._db.executemany(
            "INSERT OR REPLACE INTO prices VALUES (?, ?, ?)",
            [(symbol, at, mid) for symbol, mid in mids.items()],
        )
        self._db.execute("DELETE FROM prices WHERE at < ?", (forget_before,))
        self._db.execute("COMMIT")

    def prices(self, symbol: str, since: int) -> list[tuple[int, float]]:
        return self._db.execute(
            "SELECT at, mid FROM prices WHERE symbol = ? AND at >= ? ORDER BY at", (symbol, since)
        ).fetchall()

    def get(self, name: str) -> str | None:
        row = self._db.execute("SELECT body FROM settings WHERE name = ?", (name,)).fetchone()
        return row[0] if row else None

    def put(self, name: str, body: str) -> None:
        self._db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (name, body))

    # --- Backups ---

    @property
    def backup_folder(self) -> Path | None:
        return self.path.parent / "backups" if self.path else None

    def backups(self) -> list[Path]:
        """Those made by `back_up`, oldest first."""
        if not self.path:
            return []
        day = "[0-9]" * 4 + "-" + "[0-9]" * 2 + "-" + "[0-9]" * 2
        return sorted(self.backup_folder.glob(f"{glob.escape(self.path.stem)}-{day}.db"))

    def back_up(self, today: date) -> None:
        """Copy everything to a file for `today`, unless there is one, and keep the
        latest few. A failure is logged, as trading should go on without it."""
        if not self.path:
            return
        copy = self.backup_folder / f"{self.path.stem}-{today}.db"
        unfinished = copy.with_suffix(".part")
        try:
            if copy.exists():
                return
            self.backup_folder.mkdir(exist_ok=True)
            unfinished.unlink(missing_ok=True)
            self._db.execute("VACUUM INTO ?", (str(unfinished),))
            os.replace(unfinished, copy)  # so a file with this name is always complete
            for old in self.backups()[:-BACKUPS_KEPT]:
                old.unlink()
        except (OSError, sqlite3.Error):
            log.exception("Could not back up to %s", copy)

    def start_over(self, first: Transfer) -> Path | None:
        """Forget all trading, and begin with `first` as the only cash.

        Everything is first copied to a new file, whose path is returned. The market,
        limits, alerts, watchlist, and saved baskets and scenarios stay. In memory there is no copy.
        """
        copy = None
        if self.path:
            copy = self.path.with_name(f"{self.path.stem}-until-{now():%Y%m%d-%H%M%S-%f}.db")
            self._db.execute("VACUUM INTO ?", (str(copy),))
        self._db.execute("BEGIN IMMEDIATE")
        try:
            for table in ("orders", "ledger", "algos", "days", "instruments"):
                self._db.execute(f"DELETE FROM {table}")
            self._db.execute("DELETE FROM settings WHERE name IN ('trade_date', 'loss_stopped')")
            self._db.execute(
                "INSERT INTO ledger (kind, body) VALUES ('transfer', ?)",
                (_ledger_types["transfer"].dump_json(first).decode(),),
            )
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        self._db.execute("COMMIT")
        return copy

    def close(self) -> None:
        self._db.close()
