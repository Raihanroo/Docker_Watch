"""Tests for the daemon worker loops."""

from __future__ import annotations

import logging
from typing import Any

import pytest

from docker_watch.application.alerting import AlertService
from docker_watch.application.healing import Healer
from docker_watch.config.models import Config
from docker_watch.daemon import worker
from docker_watch.daemon.worker import Daemon, build_daemon
from docker_watch.domain.models import ContainerStat, ContainerState, EventKind, HealthStatus
from tests.conftest import FakeDocker, FakeNotifier, FakeStore


def build(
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


def make_stat(name: str, cpu: float, memory: float) -> ContainerStat:
    """Build a container statistic for the polling tests."""
    return ContainerStat(
        name=name,
        id="id",
        state=ContainerState.RUNNING,
        health=HealthStatus.HEALTHY,
        cpu_percent=cpu,
        memory_mb=100.0,
        memory_percent=memory,
        network_rx_bytes=0,
        network_tx_bytes=0,
    )


def test_a_threshold_breach_produces_an_alert() -> None:
    docker = FakeDocker(stats=[make_stat("web", 95.0, 10.0)])
    store, notifier = FakeStore(), FakeNotifier()
    daemon = build(docker, store, notifier)

    daemon._poll_once()

    assert len(notifier.messages) == 1
    assert "CPU" in notifier.messages[0]


def test_a_memory_breach_produces_an_alert() -> None:
    docker = FakeDocker(stats=[make_stat("web", 10.0, 95.0)])
    store, notifier = FakeStore(), FakeNotifier()
    daemon = build(docker, store, notifier)

    daemon._poll_once()

    assert len(notifier.messages) == 1
    assert "Memory" in notifier.messages[0]


def test_no_breach_produces_no_alert() -> None:
    docker = FakeDocker(stats=[make_stat("web", 10.0, 10.0)])
    store, notifier = FakeStore(), FakeNotifier()
    daemon = build(docker, store, notifier)

    daemon._poll_once()

    assert notifier.messages == []


def test_a_failing_poll_is_survived(monkeypatch: pytest.MonkeyPatch) -> None:
    docker = FakeDocker()
    store, notifier = FakeStore(), FakeNotifier()
    daemon = build(docker, store, notifier)

    def boom() -> Any:
        """Simulate a transient Docker failure."""
        raise RuntimeError("docker went away")

    monkeypatch.setattr(daemon._monitor, "snapshot", boom)

    daemon._poll_once()

    assert notifier.messages == []


def test_an_alert_failure_does_not_escape_the_poll_loop() -> None:
    docker = FakeDocker(stats=[make_stat("web", 95.0, 10.0)])
    store, notifier = FakeStore(), FakeNotifier()
    daemon = build(docker, store, notifier)

    def boom(*args: Any, **kwargs: Any) -> Any:
        """Simulate a storage or delivery failure."""
        del args, kwargs
        raise RuntimeError("database is locked")

    daemon._alerts.handle = boom  # type: ignore[method-assign]

    daemon._poll_once()

    assert daemon._stop.is_set() is False


def test_startup_reconciliation_handles_existing_problems() -> None:
    from docker_watch.domain.models import ContainerEvent

    docker = FakeDocker()
    docker.problems = [
        ContainerEvent(container="web", kind=EventKind.CRASH, detail="exited with code 1")
    ]
    store, notifier = FakeStore(), FakeNotifier()
    daemon = build(docker, store, notifier)

    daemon.reconcile()

    assert len(notifier.messages) == 1


def test_startup_reconciliation_survives_a_docker_failure() -> None:
    class Broken(FakeDocker):
        def list_problem_events(self) -> Any:
            """Fail the startup scan."""
            raise RuntimeError("docker went away")

    daemon = build(Broken(), FakeStore(), FakeNotifier())

    daemon.reconcile()

    assert daemon._stop.is_set() is False


def test_repeated_breaches_are_not_repeated_in_history() -> None:
    docker = FakeDocker(stats=[make_stat("web", 95.0, 10.0)])
    store, notifier = FakeStore(), FakeNotifier()
    daemon = build(docker, store, notifier)

    daemon._poll_once()
    daemon._poll_once()

    assert len(store.events) == 1


def test_the_event_loop_stops_when_asked() -> None:
    docker = FakeDocker(events=[])
    store, notifier = FakeStore(), FakeNotifier()
    daemon = build(docker, store, notifier)

    daemon.request_stop()
    daemon._event_loop()

    assert daemon._stop.is_set()


def test_the_event_loop_survives_a_broken_stream() -> None:
    class Broken(FakeDocker):
        def stream_events(self) -> Any:
            """Fail the way a restarting Docker daemon does."""
            raise RuntimeError("stream closed")

    store, notifier = FakeStore(), FakeNotifier()
    daemon = build(Broken(), store, notifier)

    daemon._event_loop()

    assert notifier.messages == []


def test_build_daemon_wires_the_real_adapters(monkeypatch: pytest.MonkeyPatch) -> None:
    created: list[str] = []

    class FakeDockerAdapter:
        """Adapter stand-in."""

        def __init__(self) -> None:
            created.append("docker")

    monkeypatch.setattr("docker_watch.daemon.worker.DockerAdapter", FakeDockerAdapter)

    daemon = build_daemon(Config())

    assert "docker" in created
    assert isinstance(daemon, Daemon)


def test_main_runs_the_daemon(monkeypatch: pytest.MonkeyPatch) -> None:
    """``python -m docker_watch.daemon.worker`` must actually start the loops."""
    ran: list[str] = []

    class FakeDaemon:
        """Records that the daemon was asked to run."""

        def prepare(self) -> None:
            """Record readiness preparation."""
            ran.append("prepare")

        def reconcile(self) -> None:
            """Record startup reconciliation."""
            ran.append("reconcile")

        def run(self) -> None:
            ran.append("run")

    monkeypatch.setattr(worker, "build_daemon", lambda: FakeDaemon())

    worker.main()

    assert ran == ["prepare", "reconcile", "run"]


def test_main_silences_the_httpx_request_log(monkeypatch: pytest.MonkeyPatch) -> None:
    """The Telegram request URL carries the bot token, so it must not be logged."""

    class FakeDaemon:
        """Records that the daemon was asked to run."""

        def prepare(self) -> None:
            """Do nothing."""

        def reconcile(self) -> None:
            """Do nothing."""

        def run(self) -> None:
            """Do nothing."""

    monkeypatch.setattr(worker, "build_daemon", lambda: FakeDaemon())
    monkeypatch.setattr(logging.getLogger("httpx"), "setLevel", lambda level: None)
    monkeypatch.setattr(logging.getLogger("httpcore"), "setLevel", lambda level: None)

    levels: list[tuple[str, int]] = []
    original = logging.getLogger

    def recording_get_logger(name: str = "") -> logging.Logger:
        logger = original(name)
        if name in ("httpx", "httpcore"):
            logger.setLevel = lambda level, _name=name: levels.append((_name, level))  # type: ignore[method-assign]
        return logger

    monkeypatch.setattr(logging, "getLogger", recording_get_logger)

    worker.main()

    assert levels == [("httpx", logging.WARNING), ("httpcore", logging.WARNING)]
