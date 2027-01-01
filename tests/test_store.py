"""Tests for the SQLite event store."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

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


def test_history_is_bounded_by_row_count(tmp_path: Path) -> None:
    store = SqliteEventStore(tmp_path / "history.db", max_rows=2)

    for index in range(3):
        store.record_event(f"web-{index}", "crash", "x")

    rows = store.events_since(0)
    assert len(rows) == 2
    assert [row["container"] for row in rows] == ["web-2", "web-1"]


def test_history_is_bounded_by_age(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = SqliteEventStore(tmp_path / "history.db", retention_days=1)
    now = int(time.time())
    store.record_event("old", "crash", "x")
    monkeypatch.setattr("docker_watch.adapters.sqlite_store.time.time", lambda: now + 172800)

    store.record_event("new", "crash", "x")

    assert [row["container"] for row in store.events_since(0)] == ["new"]


def test_history_query_honours_its_limit(tmp_path: Path) -> None:
    store = SqliteEventStore(tmp_path / "history.db")
    store.record_event("web", "crash", "first")
    store.record_event("web", "crash", "second")

    rows = store.events_since(0, limit=1)

    assert len(rows) == 1
    assert rows[0]["detail"] == "second"


def test_history_query_filters_by_container_and_kind(tmp_path: Path) -> None:
    store = SqliteEventStore(tmp_path / "history.db")
    store.record_event("web", "crash", "web crash")
    store.record_event("api", "crash", "api crash")
    store.record_event("web", "unhealthy", "web unhealthy")

    rows = store.events_since(0, container="web", kind="crash")

    assert [row["detail"] for row in rows] == ["web crash"]


def test_heal_budget_survives_a_new_store_instance(tmp_path: Path) -> None:
    path = tmp_path / "history.db"
    SqliteEventStore(path).increment_heal_attempt("web", 100)
    SqliteEventStore(path).increment_heal_attempt("web", 200)

    store = SqliteEventStore(path)
    assert store.heal_attempts("web") == 2
    assert store.last_heal_attempt_at("web") == 200

    store.reset_heal_attempts("web")
    assert store.heal_attempts("web") == 0


def test_failed_notifications_are_queued_and_retried(tmp_path: Path) -> None:
    store = SqliteEventStore(tmp_path / "history.db")
    store.queue_notification("web", "crash", "message", "discord", 10)

    pending = store.pending_notifications(10, 20)
    assert len(pending) == 1
    assert pending[0]["channel"] == "discord"

    store.reschedule_notification(pending[0]["id"], 30, 1)
    assert store.pending_notifications(10, 20) == []
    assert store.pending_notifications(30, 20)[0]["attempts"] == 1

    store.complete_notification(pending[0]["id"])
    assert store.pending_notifications(30, 20) == []


def test_duplicate_failed_notifications_are_detected(tmp_path: Path) -> None:
    store = SqliteEventStore(tmp_path / "history.db")
    store.queue_notification("web", "crash", "message", "discord", 10)

    assert store.has_pending_notification("web", "crash", "discord") is True
    assert store.has_pending_notification("web", "crash", "telegram") is False
