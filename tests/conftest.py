"""Shared test fixtures and fake port implementations."""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

import pytest

from docker_watch.domain.models import ContainerEvent, ContainerStat, ContainerState, HealthStatus
from docker_watch.ports.protocols import NotificationResult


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
        self.problems: list[ContainerEvent] = []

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

    def list_problem_events(self) -> list[ContainerEvent]:
        """Return pre-existing crash and health problems."""
        return list(self.problems)


class FakeStore:
    """In-memory event store."""

    def __init__(self) -> None:
        """Create the store with no recorded data."""
        self.events: list[tuple[str, str, str]] = []
        self.alerts: list[tuple[str, str, str]] = []
        self.clock_offset = 0
        self.heal_states: dict[str, tuple[int, int]] = {}
        self.notifications: list[dict[str, Any]] = []

    def record_event(self, container: str, kind: str, detail: str) -> None:
        """Record an event."""
        self.events.append((container, kind, detail))

    def record_alert(self, container: str, kind: str, message: str, channel: str = "") -> None:
        """Record an alert."""
        self.alerts.append((container, kind, f"{channel}:{message}"))

    def last_alert_at(self, container: str, kind: str, channel: str = "") -> int | None:
        """Return the timestamp of the most recent matching alert."""
        stamps = [
            int(time.time()) + self.clock_offset
            for name, k, message in self.alerts
            if name == container and k == kind and message.startswith(f"{channel}:")
        ]
        return max(stamps) if stamps else None

    def events_since(
        self,
        since_epoch: int,
        limit: int | None = None,
        container: str | None = None,
        kind: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return the recorded events."""
        del since_epoch, limit
        rows = [
            {"container": name, "kind": kind, "detail": detail}
            for name, kind, detail in self.events
        ]
        if container is not None:
            rows = [row for row in rows if row["container"] == container]
        if kind is not None:
            rows = [row for row in rows if row["kind"] == kind]
        return rows

    def alerts_since(self, since_epoch: int) -> list[dict[str, Any]]:
        """Return the recorded alerts."""
        del since_epoch
        return [
            {"container": name, "kind": kind, "message": message.split(":", 1)[-1]}
            for name, kind, message in self.alerts
        ]

    def heal_attempts(self, container: str) -> int:
        """Return the durable restart count."""
        return self.heal_states.get(container, (0, 0))[0]

    def increment_heal_attempt(self, container: str, timestamp: int) -> int:
        """Increment the durable restart count."""
        attempts = self.heal_attempts(container) + 1
        self.heal_states[container] = (attempts, timestamp)
        return attempts

    def last_heal_attempt_at(self, container: str) -> int | None:
        """Return the latest successful restart timestamp."""
        timestamp = self.heal_states.get(container, (0, 0))[1]
        return timestamp or None

    def reset_heal_attempts(self, container: str) -> None:
        """Clear the restart budget."""
        self.heal_states.pop(container, None)

    def queue_notification(
        self, container: str, kind: str, message: str, channel: str, timestamp: int
    ) -> None:
        """Queue a failed delivery."""
        self.notifications.append(
            {
                "id": len(self.notifications) + 1,
                "container": container,
                "kind": kind,
                "message": message,
                "channel": channel,
                "due_at": timestamp,
                "attempts": 0,
            }
        )

    def pending_notifications(self, due_epoch: int, limit: int) -> list[dict[str, Any]]:
        """Return due failed deliveries."""
        return [item for item in self.notifications if item["due_at"] <= due_epoch][:limit]

    def has_pending_notification(self, container: str, kind: str, channel: str) -> bool:
        """Return True when a failed delivery is already queued."""
        return any(
            item["container"] == container and item["kind"] == kind and item["channel"] == channel
            for item in self.notifications
        )

    def complete_notification(self, notification_id: int) -> None:
        """Remove a queued delivery."""
        self.notifications = [item for item in self.notifications if item["id"] != notification_id]

    def reschedule_notification(self, notification_id: int, due_epoch: int, attempts: int) -> None:
        """Reschedule a queued delivery."""
        for item in self.notifications:
            if item["id"] == notification_id:
                item["due_at"] = due_epoch
                item["attempts"] = attempts


class FakeNotifier:
    """Notifier that records the messages it was given."""

    def __init__(self, succeed: bool = True) -> None:
        """Create the notifier, optionally simulating a delivery failure."""
        self.messages: list[str] = []
        self.succeed = succeed
        self.channel_results: dict[str, bool] = {}

    def channels(self) -> list[str]:
        """Return the configured channel names."""
        return ["test"]

    def send_all(self, message: str, channels: list[str] | None = None) -> list[NotificationResult]:
        """Record the message and report each configured outcome."""
        self.messages.append(message)
        selected = channels or self.channels()
        return [
            NotificationResult(
                sent=self.channel_results.get(channel, self.succeed), channel=channel
            )
            for channel in selected
        ]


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
