"""Port definitions.

Each protocol is a contract. The application layer depends only on these,
never on the Docker SDK, SQLite or HTTP.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from docker_watch.domain.models import ContainerEvent, ContainerStat

EventPayload = dict[str, Any]


@dataclass(frozen=True, slots=True)
class NotificationResult:
    """Outcome of one notification-channel delivery attempt."""

    sent: bool
    channel: str
    error: str | None = None


@runtime_checkable
class DockerPort(Protocol):
    """Read access to the Docker engine plus the controls the healer needs."""

    def list_stats(self) -> list[ContainerStat]:
        """Return a resource snapshot for every running container."""
        ...

    def read_logs(self, container: str, tail: int) -> list[str]:
        """Return the last ``tail`` log lines of a container."""
        ...

    def stream_logs(self, container: str) -> Iterator[str]:
        """Yield log lines as they are produced."""
        ...

    def stream_events(self) -> Iterator[EventPayload]:
        """Yield raw Docker events as they occur."""
        ...

    def restart(self, container: str) -> None:
        """Restart a container by name."""
        ...

    def is_available(self) -> bool:
        """Return True when the engine is reachable."""
        ...

    def list_problem_events(self) -> list[ContainerEvent]:
        """Return crash and health problems already present on the engine."""
        ...


@runtime_checkable
class EventStorePort(Protocol):
    """Durable storage for observed events and sent alerts."""

    def record_event(self, container: str, kind: str, detail: str) -> None:
        """Persist an observed event."""
        ...

    def record_alert(self, container: str, kind: str, message: str, channel: str = "") -> None:
        """Persist an alert that was dispatched."""
        ...

    def last_alert_at(self, container: str, kind: str, channel: str = "") -> int | None:
        """Return the timestamp of the most recent alert, if any."""
        ...

    def events_since(
        self,
        since_epoch: int,
        limit: int | None = None,
        container: str | None = None,
        kind: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return events recorded at or after the given timestamp."""
        ...

    def alerts_since(self, since_epoch: int) -> list[dict[str, Any]]:
        """Return alerts recorded at or after the given timestamp."""
        ...

    def heal_attempts(self, container: str) -> int:
        """Return the durable restart count for a container."""
        ...

    def increment_heal_attempt(self, container: str, timestamp: int) -> int:
        """Increment and return the durable restart count for a container."""
        ...

    def last_heal_attempt_at(self, container: str) -> int | None:
        """Return the timestamp of the latest successful restart."""
        ...

    def reset_heal_attempts(self, container: str) -> None:
        """Clear the restart budget after a container has remained stable."""
        ...

    def queue_notification(
        self, container: str, kind: str, message: str, channel: str, timestamp: int
    ) -> None:
        """Persist a failed delivery for a later retry."""
        ...

    def pending_notifications(self, due_epoch: int, limit: int) -> list[dict[str, Any]]:
        """Return failed deliveries that are due for another attempt."""
        ...

    def has_pending_notification(self, container: str, kind: str, channel: str) -> bool:
        """Return True when a failed delivery is already queued for retry."""
        ...

    def complete_notification(self, notification_id: int) -> None:
        """Remove a notification after successful delivery."""
        ...

    def reschedule_notification(self, notification_id: int, due_epoch: int, attempts: int) -> None:
        """Store the next retry time and attempt count for a notification."""
        ...


@runtime_checkable
class NotifierPort(Protocol):
    """Delivery of alert messages to an external channel."""

    def channels(self) -> list[str]:
        """Return the configured channel names."""
        ...

    def send_all(
        self, message: str, channels: Sequence[str] | None = None
    ) -> list[NotificationResult]:
        """Send a message to the selected channels and report each outcome."""
        ...


@runtime_checkable
class AuditorPort(Protocol):
    """Inspection of the engine and the containers running on it."""

    def audit(self) -> list[tuple[str, str, str]]:
        """Return findings as ``(severity, target, message)`` tuples."""
        ...


@runtime_checkable
class ClassifierPort(Protocol):
    """Translation of raw engine events into domain events."""

    def classify(self, event: EventPayload) -> ContainerEvent | None:
        """Return the domain event, or None when the event carries no signal."""
        ...
