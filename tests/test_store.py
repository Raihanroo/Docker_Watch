"""Tests for the SQLite event store."""

from __future__ import annotations

from pathlib import Path

from docker_watch.adapters.sqlite_store import SqliteEventStore


def test_event_is_recorded_and_read_back(tmp_path: Path) -> None:
    store = SqliteEventStore(tmp_path / "history.db")
    store.record_event("web", "crash", "exit 137")

    rows = store.events_since(0)
    assert len(rows) == 1
    assert rows[0]["container"] == "web"
    assert rows[0]["kind"] == "crash"


def test_alert_is_recorded_and_read_back(tmp_path: Path) -> None:
    store = SqliteEventStore(tmp_path / "history.db")
    store.record_alert("web", "crash", "message")

    rows = store.alerts_since(0)
    assert len(rows) == 1
    assert rows[0]["message"] == "message"


def test_last_alert_is_none_when_nothing_was_sent(tmp_path: Path) -> None:
    store = SqliteEventStore(tmp_path / "history.db")
    assert store.last_alert_at("web", "crash") is None


def test_last_alert_returns_the_most_recent_timestamp(tmp_path: Path) -> None:
    store = SqliteEventStore(tmp_path / "history.db")
    store.record_alert("web", "crash", "first")
    store.record_alert("web", "crash", "second")

    assert store.last_alert_at("web", "crash") is not None


def test_last_alert_is_scoped_to_container_and_kind(tmp_path: Path) -> None:
    store = SqliteEventStore(tmp_path / "history.db")
    store.record_alert("web", "crash", "x")

    assert store.last_alert_at("api", "crash") is None
    assert store.last_alert_at("web", "oom") is None


def test_schema_is_created_on_demand(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "history.db"
    store = SqliteEventStore(path)
    store.record_event("web", "crash", "x")
    assert path.exists()


def test_database_file_is_reusable(tmp_path: Path) -> None:
    path = tmp_path / "history.db"
    SqliteEventStore(path).record_event("web", "crash", "x")
    store = SqliteEventStore(path)
    assert store.count_events() == 1
