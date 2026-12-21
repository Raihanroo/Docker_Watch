"""Alerting use-case.

Decides whether an event deserves an alert, formats the message and hands it
to the notifier. The cooldown check lives here rather than in the adapter so
that the rule is visible and testable in one place.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from docker_watch.config.models import Config
from docker_watch.domain.models import EventKind
from docker_watch.ports.protocols import DockerPort, EventStorePort, NotifierPort
from docker_watch.security.redaction import redact

#: Titles shown at the top of an alert message.
EVENT_TITLES: dict[EventKind, str] = {
    EventKind.CRASH: "CONTAINER CRASHED",
    EventKind.OOM: "CONTAINER KILLED (OUT OF MEMORY)",
    EventKind.UNHEALTHY: "CONTAINER UNHEALTHY",
    EventKind.HIGH_CPU: "HIGH CPU USAGE",
    EventKind.HIGH_MEMORY: "HIGH MEMORY USAGE",
    EventKind.AUTO_RESTART: "AUTO-RESTART",
    EventKind.HEAL_GIVEUP: "AUTO-HEAL GIVE UP",
}

#: Number of log lines attached to an alert.
LOG_TAIL_LINES = 15

#: Maximum number of characters taken from the attached log output.
LOG_CHARACTER_LIMIT = 1200


@dataclass(frozen=True, slots=True)
class AlertOutcome:
    """Result of processing one event."""

    alerted: bool
    reason: str


class AlertService:
    """Turns container events into alerts, respecting the cooldown."""

    def __init__(
        self,
        config: Config,
        store: EventStorePort,
        notifier: NotifierPort,
        docker: DockerPort | None = None,
    ) -> None:
        """Create the service with its collaborators."""
        self._config = config
        self._store = store
        self._notifier = notifier
        self._docker = docker

    def in_cooldown(self, container: str, kind: str) -> bool:
        """Return True when an alert for this container and kind was recent."""
        last = self._store.last_alert_at(container, kind)
        if last is None:
            return False
        window = self._config.cooldown_minutes * 60
        return (time.time() - last) < window

    def handle(
        self, container: str, kind: EventKind, detail: str, *, record: bool = True
    ) -> AlertOutcome:
        """Record the event and send an alert when allowed."""
        if record:
            self._store.record_event(container, kind.value, detail)

        if self.in_cooldown(container, kind.value):
            return AlertOutcome(alerted=False, reason="cooldown")

        message = self.format_message(container, kind, detail)
        sent = self._notifier.send(message)

        if sent:
            self._store.record_alert(container, kind.value, message)
            return AlertOutcome(alerted=True, reason="sent")

        return AlertOutcome(alerted=False, reason="delivery-failed")

    def format_message(self, container: str, kind: EventKind, detail: str) -> str:
        """Build the alert body for an event."""
        title = EVENT_TITLES.get(kind, kind.value.upper())
        lines = [f"[{title}] {container}", detail]

        logs = self._recent_logs(container)
        if logs:
            lines.extend(["", "Last log lines:", logs])

        return redact("\n".join(lines))

    def _recent_logs(self, container: str) -> str:
        """Return the tail of the container log, or an empty string."""
        if self._docker is None:
            return ""
        try:
            lines = self._docker.read_logs(container, tail=LOG_TAIL_LINES)
        except Exception:
            return "(log unavailable)"

        if not lines:
            return ""
        joined = "\n".join(lines[-LOG_TAIL_LINES:])
        return joined[-LOG_CHARACTER_LIMIT:]
