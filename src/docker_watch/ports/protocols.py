"""Port definitions.

Each protocol is a contract. The application layer depends only on these,
never on the Docker SDK, SQLite or HTTP.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, Protocol, runtime_checkable

from docker_watch.domain.models import ContainerEvent, ContainerStat

EventPayload = dict[str, Any]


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


@runtime_checkable
class EventStorePort(Protocol):
    """Durable storage for observed events and sent alerts."""

    def record_event(self, container: str, kind: str, detail: str) -> None:
        """Persist an observed event."""
        ...

    def record_alert(self, container: str, kind: str, message: str) -> None:
        """Persist an alert that was dispatched."""
        ...

    def last_alert_at(self, container: str, kind: str) -> int | None:
        """Return the timestamp of the most recent alert, if any."""
        ...

    def events_since(self, since_epoch: int) -> list[dict[str, Any]]:
        """Return events recorded at or after the given timestamp."""
        ...

    def alerts_since(self, since_epoch: int) -> list[dict[str, Any]]:
        """Return alerts recorded at or after the given timestamp."""
        ...


@runtime_checkable
class NotifierPort(Protocol):
    """Delivery of alert messages to an external channel."""

    def send(self, message: str) -> bool:
        """Send a message and return True when it was accepted."""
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
