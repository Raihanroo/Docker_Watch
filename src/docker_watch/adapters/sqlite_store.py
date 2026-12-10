"""SQLite event store.

All statements are parameterised; no SQL is built by string interpolation.
The connection is closed explicitly because the context manager on a
connection only commits the transaction.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    container TEXT NOT NULL,
    kind TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);
CREATE INDEX IF NOT EXISTS idx_events_container ON events(container, kind);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER NOT NULL,
    container TEXT NOT NULL,
    kind TEXT NOT NULL,
    message TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_alerts_ts ON alerts(ts);
CREATE INDEX IF NOT EXISTS idx_alerts_container ON alerts(container, kind);
"""


class SqliteEventStore:
    """Stores observed events and dispatched alerts on disk."""

    def __init__(self, path: Path) -> None:
        """Create the store, pointing at the given database file."""
        self._path = path

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Yield a connection with the schema in place, then close it."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self._path)
        connection.row_factory = sqlite3.Row
        try:
            connection.executescript(SCHEMA)
            yield connection
            connection.commit()
        finally:
            connection.close()

    def record_event(self, container: str, kind: str, detail: str) -> None:
        """Persist an observed event."""
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO events (ts, container, kind, detail) VALUES (?, ?, ?, ?)",
                (int(time.time()), container, kind, detail),
            )

    def record_alert(self, container: str, kind: str, message: str) -> None:
        """Persist an alert that was dispatched."""
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO alerts (ts, container, kind, message) VALUES (?, ?, ?, ?)",
                (int(time.time()), container, kind, message),
            )

    def last_alert_at(self, container: str, kind: str) -> int | None:
        """Return the timestamp of the most recent matching alert."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT MAX(ts) AS ts FROM alerts WHERE container = ? AND kind = ?",
                (container, kind),
            ).fetchone()
        if row is None or row["ts"] is None:
            return None
        return int(row["ts"])

    def events_since(self, since_epoch: int) -> list[dict[str, Any]]:
        """Return events recorded at or after the given timestamp."""
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT id, ts, container, kind, detail FROM events WHERE ts >= ? ORDER BY ts DESC",
                (since_epoch,),
            ).fetchall()
        return [dict(row) for row in rows]

    def alerts_since(self, since_epoch: int) -> list[dict[str, Any]]:
        """Return alerts recorded at or after the given timestamp."""
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT id, ts, container, kind, message FROM alerts "
                "WHERE ts >= ? ORDER BY ts DESC",
                (since_epoch,),
            ).fetchall()
        return [dict(row) for row in rows]

    def count_events(self) -> int:
        """Return the total number of stored events, used by tests."""
        with self._connect() as connection:
            row = connection.execute("SELECT COUNT(*) AS total FROM events").fetchone()
        return int(row["total"])
