"""Tests for the daemon worker and its lifecycle helpers."""

from __future__ import annotations

from pathlib import Path

import pytest
from tests.conftest import FakeDocker, FakeNotifier, FakeStore

from docker_watch.application.alerting import AlertService
from docker_watch.application.healing import Healer
from docker_watch.config.models import Config
from docker_watch.daemon import lifecycle
from docker_watch.daemon.worker import Daemon
from docker_watch.domain.models import EventKind


def build_daemon(
    docker: FakeDocker,
    store: FakeStore,
    notifier: FakeNotifier,
    auto_heal: bool = False,
) -> Daemon:
    """Build a daemon with fake collaborators."""
    config = Config(auto_heal=auto_heal, heal_delay_seconds=0)
    alerts = AlertService(config, store, notifier, docker)
    healer = Healer(config, docker, store)
    return Daemon(config, docker, store, alerts, healer)


def test_a_crash_event_produces_an_alert() -> None:
    docker = FakeDocker(
        events=[{"Action": "die", "Actor": {"Attributes": {"name": "web", "exitCode": "137"}}}]
    )
    store, notifier = FakeStore(), FakeNotifier()
    daemon = build_daemon(docker, store, notifier)

    for raw_event in docker.stream_events():
        daemon._process_event(raw_event)

    assert len(notifier.messages) == 1
    assert len(store.events) == 1


def test_a_graceful_stop_produces_nothing() -> None:
    docker = FakeDocker(
        events=[{"Action": "die", "Actor": {"Attributes": {"name": "web", "exitCode": "0"}}}]
    )
    store, notifier = FakeStore(), FakeNotifier()
    daemon = build_daemon(docker, store, notifier)

    for raw_event in docker.stream_events():
        daemon._process_event(raw_event)

    assert notifier.messages == []
    assert store.events == []


def test_auto_heal_restarts_the_container() -> None:
    docker = FakeDocker(
        events=[{"Action": "die", "Actor": {"Attributes": {"name": "web", "exitCode": "137"}}}]
    )
    store, notifier = FakeStore(), FakeNotifier()
    daemon = build_daemon(docker, store, notifier, auto_heal=True)

    for raw_event in docker.stream_events():
        daemon._process_event(raw_event)

    assert docker.restarted == ["web"]


def test_an_unhealthy_event_is_handled() -> None:
    docker = FakeDocker(
        events=[
            {
                "Action": "health_status: unhealthy",
                "Actor": {"Attributes": {"name": "db", "health_status": "unhealthy"}},
            }
        ]
    )
    store, notifier = FakeStore(), FakeNotifier()
    daemon = build_daemon(docker, store, notifier)

    for raw_event in docker.stream_events():
        daemon._process_event(raw_event)

    assert len(notifier.messages) == 1
    assert "UNHEALTHY" in notifier.messages[0]


def test_request_stop_sets_the_stop_flag() -> None:
    docker, store, notifier = FakeDocker(), FakeStore(), FakeNotifier()
    daemon = build_daemon(docker, store, notifier)

    daemon.request_stop(15)

    assert daemon._stop.is_set()


def test_pid_file_is_absent_when_the_daemon_never_ran(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lifecycle, "home_dir", lambda: tmp_path)
    assert lifecycle.read_pid() is None


def test_a_stale_pid_file_is_removed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lifecycle, "home_dir", lambda: tmp_path)
    pid_file = tmp_path / "dwatch.pid"
    pid_file.write_text("999999999", encoding="utf-8")

    assert lifecycle.read_pid() is None
    assert not pid_file.exists()


def test_a_corrupt_pid_file_is_removed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lifecycle, "home_dir", lambda: tmp_path)
    pid_file = tmp_path / "dwatch.pid"
    pid_file.write_text("not-a-number", encoding="utf-8")

    assert lifecycle.read_pid() is None
    assert not pid_file.exists()


def test_status_reports_not_running(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lifecycle, "home_dir", lambda: tmp_path)
    assert "Not running" in lifecycle.daemon_status()


def test_stopping_a_daemon_that_is_not_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lifecycle, "home_dir", lambda: tmp_path)
    stopped, message = lifecycle.stop_daemon()
    assert stopped is False
    assert "not running" in message.lower()


def test_starting_twice_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lifecycle, "home_dir", lambda: tmp_path)
    monkeypatch.setattr(lifecycle, "read_pid", lambda: 4242)

    started, message = lifecycle.start_daemon()

    assert started is False
    assert "already running" in message.lower()


def test_heal_give_up_is_reported_through_the_store() -> None:
    docker, store = FakeDocker(), FakeStore()
    config = Config(auto_heal=True, max_restarts=1, heal_delay_seconds=0)
    healer = Healer(config, docker, store)

    healer.heal("web", EventKind.CRASH)
    outcome = healer.heal("web", EventKind.CRASH)

    assert outcome.restarted is False
    assert any(kind == EventKind.HEAL_GIVEUP.value for _, kind, _ in store.events)
