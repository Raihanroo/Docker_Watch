"""Tests for the Docker event classification."""

from __future__ import annotations

from docker_watch.domain.events import classify_event
from docker_watch.domain.models import EventKind


def test_crash_is_detected() -> None:
    event = classify_event(
        {"Action": "die", "Actor": {"Attributes": {"name": "web", "exitCode": "137"}}}
    )
    assert event is not None
    assert event.kind is EventKind.CRASH
    assert event.container == "web"
    assert event.exit_code == 137


def test_graceful_stop_is_ignored() -> None:
    assert (
        classify_event({"Action": "die", "Actor": {"Attributes": {"name": "web", "exitCode": "0"}}})
        is None
    )


def test_missing_exit_code_is_ignored() -> None:
    assert classify_event({"Action": "die", "Actor": {"Attributes": {"name": "web"}}}) is None


def test_oom_is_detected() -> None:
    event = classify_event({"Action": "oom", "Actor": {"Attributes": {"name": "api"}}})
    assert event is not None
    assert event.kind is EventKind.OOM
    assert event.container == "api"


def test_unhealthy_health_status_is_detected() -> None:
    event = classify_event(
        {
            "Action": "health_status: unhealthy",
            "Actor": {"Attributes": {"name": "db", "health_status": "unhealthy"}},
        }
    )
    assert event is not None
    assert event.kind is EventKind.UNHEALTHY


def test_healthy_health_status_is_ignored() -> None:
    assert (
        classify_event(
            {
                "Action": "health_status: healthy",
                "Actor": {"Attributes": {"name": "db", "health_status": "healthy"}},
            }
        )
        is None
    )


def test_unrelated_action_is_ignored() -> None:
    assert classify_event({"Action": "start", "Actor": {"Attributes": {"name": "web"}}}) is None


def test_invalid_exit_code_is_treated_as_graceful() -> None:
    assert (
        classify_event(
            {"Action": "die", "Actor": {"Attributes": {"name": "web", "exitCode": "abc"}}}
        )
        is None
    )
