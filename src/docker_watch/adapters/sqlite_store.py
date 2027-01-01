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

from docker_watch.security.runtime import ensure_private_directory, restrict_file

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
    message TEXT NOT NULL DEFAULT '',
    channel TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_alerts_ts ON alerts(ts);
CREATE INDEX IF NOT EXISTS idx_alerts_container ON alerts(container, kind);

CREATE TABLE IF NOT EXISTS heal_state (
    container TEXT PRIMARY KEY,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_attempt_at INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS notification_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    due_at INTEGER NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    container TEXT NOT NULL,
    kind TEXT NOT NULL,
    message TEXT NOT NULL,
    channel TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_notification_queue_due ON notification_queue(due_at);
"""

SECONDS_PER_DAY = 86400


class SqliteEventStore:
    """Stores observed events and dispatched alerts on disk."""

    def __init__(self, path: Path, retention_days: int = 30, max_rows: int = 5000) -> None:
        """Create the store, pointing at the given database file."""
        self._path = path
        self._retention_days = retention_days
        self._max_rows = max_rows

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Yield a connection with the schema in place, then close it."""
        ensure_private_directory(self._path.parent)
        connection = sqlite3.connect(self._path)
        restrict_file(self._path)
        connection.row_factory = sqlite3.Row
        try:
            connection.executescript(SCHEMA)
            self._migrate(connection)
            yield connection
            connection.commit()
        finally:
            connection.close()

    def _migrate(self, connection: sqlite3.Connection) -> None:
        """Add columns introduced after the first released schema."""
        columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(alerts)").fetchall()
        }
        if "channel" not in columns:
            connection.execute("ALTER TABLE alerts ADD COLUMN channel TEXT NOT NULL DEFAULT ''")

    def _prune(self, connection: sqlite3.Connection) -> None:
        """Keep history bounded by age and row count."""
        cutoff = int(time.time()) - self._retention_days * SECONDS_PER_DAY
        connection.execute("DELETE FROM events WHERE ts < ?", (cutoff,))
        connection.execute("DELETE FROM alerts WHERE ts < ?", (cutoff,))
        connection.execute(
            "DELETE FROM events WHERE id NOT IN "
            "(SELECT id FROM events ORDER BY ts DESC, id DESC LIMIT ?)",
            (self._max_rows,),
        )
        connection.execute(
            "DELETE FROM alerts WHERE id NOT IN "
            "(SELECT id FROM alerts ORDER BY ts DESC, id DESC LIMIT ?)",
            (self._max_rows,),
        )

    def record_event(self, container: str, kind: str, detail: str) -> None:
        """Persist an observed event."""
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO events (ts, container, kind, detail) VALUES (?, ?, ?, ?)",
                (int(time.time()), container, kind, detail),
            )
            self._prune(connection)

    def record_alert(self, container: str, kind: str, message: str, channel: str = "") -> None:
        """Persist an alert that was dispatched."""
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO alerts (ts, container, kind, message, channel) VALUES (?, ?, ?, ?, ?)",
                (int(time.time()), container, kind, message, channel),
            )
            self._prune(connection)

    def last_alert_at(self, container: str, kind: str, channel: str = "") -> int | None:
        """Return the timestamp of the most recent matching alert."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT MAX(ts) AS ts FROM alerts WHERE container = ? AND kind = ? AND channel = ?",
                (container, kind, channel),
            ).fetchone()
        if row is None or row["ts"] is None:
            return None
        return int(row["ts"])

    def events_since(
        self,
        since_epoch: int,
        limit: int | None = None,
        container: str | None = None,
        kind: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return events recorded at or after the given timestamp."""
        with self._connect() as connection:
            query = "SELECT id, ts, container, kind, detail FROM events WHERE ts >= ?"
            conditions: list[int | str] = [since_epoch]
            if container is not None:
                query += " AND container = ?"
                conditions.append(container)
            if kind is not None:
                query += " AND kind = ?"
                conditions.append(kind)
            query += " ORDER BY ts DESC, id DESC"
            if limit is not None:
                query += " LIMIT ?"
                conditions.append(limit)
            rows = connection.execute(query, tuple(conditions)).fetchall()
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

    def heal_attempts(self, container: str) -> int:
        """Return the durable restart count for a container."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT attempts FROM heal_state WHERE container = ?", (container,)
            ).fetchone()
        return int(row["attempts"]) if row is not None else 0

    def increment_heal_attempt(self, container: str, timestamp: int) -> int:
        """Increment and return the durable restart count for a container."""
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO heal_state (container, attempts, last_attempt_at) VALUES (?, 1, ?) "
                "ON CONFLICT(container) DO UPDATE SET attempts = attempts + 1, "
                "last_attempt_at = excluded.last_attempt_at",
                (container, timestamp),
            )
            row = connection.execute(
                "SELECT attempts FROM heal_state WHERE container = ?", (container,)
            ).fetchone()
        return int(row["attempts"])

    def last_heal_attempt_at(self, container: str) -> int | None:
        """Return the timestamp of the latest successful restart."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT last_attempt_at FROM heal_state WHERE container = ?", (container,)
            ).fetchone()
        if row is None or not row["last_attempt_at"]:
            return None
        return int(row["last_attempt_at"])

    def reset_heal_attempts(self, container: str) -> None:
        """Clear the restart budget for a container."""
        with self._connect() as connection:
            connection.execute("DELETE FROM heal_state WHERE container = ?", (container,))

    def queue_notification(
        self, container: str, kind: str, message: str, channel: str, timestamp: int
    ) -> None:
        """Persist a failed delivery for a later retry."""
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO notification_queue "
                "(due_at, container, kind, message, channel) VALUES (?, ?, ?, ?, ?)",
                (timestamp, container, kind, message, channel),
            )

    def pending_notifications(self, due_epoch: int, limit: int) -> list[dict[str, Any]]:
        """Return failed deliveries that are due for another attempt."""
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT id, container, kind, message, channel, attempts FROM notification_queue "
                "WHERE due_at <= ? ORDER BY due_at, id LIMIT ?",
                (due_epoch, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def has_pending_notification(self, container: str, kind: str, channel: str) -> bool:
        """Return True when a failed delivery is already queued for retry."""
        with self._connect() as connection:
            row = connection.execute(
                "SELECT 1 FROM notification_queue "
                "WHERE container = ? AND kind = ? AND channel = ? LIMIT 1",
                (container, kind, channel),
            ).fetchone()
        return row is not None

    def complete_notification(self, notification_id: int) -> None:
        """Remove a notification after successful delivery."""
        with self._connect() as connection:
            connection.execute("DELETE FROM notification_queue WHERE id = ?", (notification_id,))

    def reschedule_notification(self, notification_id: int, due_epoch: int, attempts: int) -> None:
        """Store the next retry time and attempt count for a notification."""
        with self._connect() as connection:
            connection.execute(
                "UPDATE notification_queue SET due_at = ?, attempts = ? WHERE id = ?",
                (due_epoch, attempts, notification_id),
            )
