"""Shared test fixtures and fake port implementations."""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

import pytest

from docker_watch.domain.models import ContainerStat, ContainerState, HealthStatus


class FakeDocker:
    """In-memory Docker port used across the test suite."""

    def __init__(
        self,
        stats: list[ContainerStat] | None = None,
        logs: dict[str, list[str]] | None = None,
        events: list[dict[str, Any]] | None = None,
        available: bool = True,
    ) -> None:
        """Create the fake with the data the test wants it to return."""
        self._stats = stats or []
        self._logs = logs or {}
        self._events = events or []
        self._available = available
        self.restarted: list[str] = []
        self.restart_error: Exception | None = None

    def list_stats(self) -> list[ContainerStat]:
        """Return the configured statistics."""
        return list(self._stats)

    def read_logs(self, container: str, tail: int) -> list[str]:
        """Return the configured log lines."""
        return list(self._logs.get(container, []))[-tail:]

    def stream_logs(self, container: str) -> Iterator[str]:
        """Yield the configured log lines."""
        yield from self._logs.get(container, [])

    def stream_events(self) -> Iterator[dict[str, Any]]:
        """Yield the configured events."""
        yield from self._events

    def restart(self, container: str) -> None:
        """Record a restart request."""
        if self.restart_error is not None:
            raise self.restart_error
        self.restarted.append(container)

    def is_available(self) -> bool:
        """Return the configured availability."""
        return self._available


class FakeStore:
    """In-memory event store."""

    def __init__(self) -> None:
        """Create the store with no recorded data."""
        self.events: list[tuple[str, str, str]] = []
        self.alerts: list[tuple[str, str, str]] = []
        self.clock_offset = 0

    def record_event(self, container: str, kind: str, detail: str) -> None:
        """Record an event."""
        self.events.append((container, kind, detail))

    def record_alert(self, container: str, kind: str, message: str) -> None:
        """Record an alert."""
        self.alerts.append((container, kind, message))

    def last_alert_at(self, container: str, kind: str) -> int | None:
        """Return the timestamp of the most recent matching alert."""
        stamps = [
            int(time.time()) + self.clock_offset
            for name, k, _ in self.alerts
            if name == container and k == kind
        ]
        return max(stamps) if stamps else None

    def events_since(self, since_epoch: int) -> list[dict[str, Any]]:
        """Return the recorded events."""
        del since_epoch
        return [
            {"container": name, "kind": kind, "detail": detail}
            for name, kind, detail in self.events
        ]

    def alerts_since(self, since_epoch: int) -> list[dict[str, Any]]:
        """Return the recorded alerts."""
        del since_epoch
        return [
            {"container": name, "kind": kind, "message": message}
            for name, kind, message in self.alerts
        ]


class FakeNotifier:
    """Notifier that records the messages it was given."""

    def __init__(self, succeed: bool = True) -> None:
        """Create the notifier, optionally simulating a delivery failure."""
        self.messages: list[str] = []
        self.succeed = succeed

    def send(self, message: str) -> bool:
        """Record the message and report the configured outcome."""
        self.messages.append(message)
        return self.succeed


@pytest.fixture
def fake_docker() -> FakeDocker:
    """Return a fake Docker port with no containers."""
    return FakeDocker()


@pytest.fixture
def fake_store() -> FakeStore:
    """Return a fake event store."""
    return FakeStore()


@pytest.fixture
def fake_notifier() -> FakeNotifier:
    """Return a fake notifier."""
    return FakeNotifier()


@pytest.fixture
def sample_stat() -> ContainerStat:
    """Return a representative container statistic."""
    return ContainerStat(
        name="web",
        id="abc123",
        state=ContainerState.RUNNING,
        health=HealthStatus.HEALTHY,
        cpu_percent=12.5,
        memory_mb=128.0,
        memory_percent=8.0,
        network_rx_bytes=1024,
        network_tx_bytes=2048,
    )
