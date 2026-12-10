"""Event classification.

Docker emits a stream of low-level actions. This module maps the relevant
ones onto the domain vocabulary, and nothing else.
"""

from __future__ import annotations

from typing import Any

from docker_watch.domain.models import ContainerEvent, EventKind

EventPayload = dict[str, Any]


def classify_event(event: EventPayload) -> ContainerEvent | None:
    """Map a raw Docker event onto a domain event.

    Returns None for actions that carry no signal for the user, which lets the
    caller filter without duplicating the rules.
    """
    action = str(event.get("Action") or event.get("status") or "")
    attributes = _extract_attributes(event)
    name = attributes.get("name") or attributes.get("container") or "unknown"

    if action == "oom":
        return ContainerEvent(
            container=name,
            kind=EventKind.OOM,
            detail="Container was killed after exceeding its memory limit",
            attributes=attributes,
        )

    if action == "die":
        exit_code = _parse_int(attributes.get("exitCode"))
        if exit_code in (0, None):
            return None
        return ContainerEvent(
            container=name,
            kind=EventKind.CRASH,
            detail=f"Container exited with code {exit_code}",
            exit_code=exit_code,
            attributes=attributes,
        )

    if action.startswith("health_status"):
        status = attributes.get("health_status", "")
        if status != "unhealthy":
            return None
        return ContainerEvent(
            container=name,
            kind=EventKind.UNHEALTHY,
            detail="Healthcheck reported the container as unhealthy",
            attributes=attributes,
        )

    return None


def _extract_attributes(event: EventPayload) -> dict[str, str]:
    """Pull the actor attributes out of a Docker event payload."""
    actor = event.get("Actor") or {}
    raw = actor.get("Attributes") or {}
    return {str(key): str(value) for key, value in raw.items()}


def _parse_int(value: str | None) -> int | None:
    """Parse an integer, returning None when the value is absent or invalid."""
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
