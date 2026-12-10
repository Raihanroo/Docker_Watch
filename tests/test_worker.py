"""Tests for the daemon worker loops."""

from __future__ import annotations

from typing import Any

import pytest
from tests.conftest import FakeDocker, FakeNotifier, FakeStore

from docker_watch.application.alerting import AlertService
from docker_watch.application.healing import Healer
from docker_watch.config.models import Config
from docker_watch.daemon.worker import Daemon, build_daemon
from docker_watch.domain.models import ContainerStat, ContainerState, HealthStatus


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
