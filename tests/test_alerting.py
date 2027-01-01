"""Tests for the alerting rules and the cooldown."""

from __future__ import annotations

from docker_watch.application.alerting import AlertService
from docker_watch.config.models import Config
from docker_watch.domain.models import EventKind
from docker_watch.ports.protocols import NotificationResult
from tests.conftest import FakeDocker, FakeNotifier, FakeStore


def make_service(
    store: FakeStore,
    notifier: FakeNotifier,
    docker: FakeDocker | None = None,
    cooldown_minutes: int = 10,
) -> AlertService:
    """Build an alert service with the given collaborators."""
    config = Config(cooldown_minutes=cooldown_minutes)
    return AlertService(config, store, notifier, docker)


def _raise_on_read(container: str, tail: int) -> list[str]:
    """Stand in for a log read that fails."""
    del container, tail
    raise RuntimeError("no such container")


def test_first_event_produces_an_alert() -> None:
    store, notifier = FakeStore(), FakeNotifier()
    service = make_service(store, notifier)

    outcome = service.handle("web", EventKind.CRASH, "exit code 137")

    assert outcome.alerted is True
    assert outcome.reason == "sent"
    assert len(store.alerts) == 1
    assert len(store.events) == 1


def test_second_event_in_cooldown_is_suppressed() -> None:
    store, notifier = FakeStore(), FakeNotifier()
    service = make_service(store, notifier)

    service.handle("web", EventKind.CRASH, "exit 137")
    outcome = service.handle("web", EventKind.CRASH, "exit 137")

    assert outcome.alerted is False
    assert outcome.reason == "cooldown"
    assert len(notifier.messages) == 1
    assert len(store.alerts) == 1


def test_cooldown_is_per_container_and_kind() -> None:
    store, notifier = FakeStore(), FakeNotifier()
    service = make_service(store, notifier)

    service.handle("web", EventKind.CRASH, "exit 137")

    assert service.handle("api", EventKind.CRASH, "exit 137").alerted is True
    assert service.handle("web", EventKind.UNHEALTHY, "sick").alerted is True


def test_cooldown_expires() -> None:
    store, notifier = FakeStore(), FakeNotifier()
    service = make_service(store, notifier, cooldown_minutes=1)

    service.handle("web", EventKind.CRASH, "exit 137")
    store.clock_offset = -120

    assert service.handle("web", EventKind.CRASH, "exit 137").alerted is True


def test_failed_delivery_is_not_recorded_as_an_alert() -> None:
    store, notifier = FakeStore(), FakeNotifier(succeed=False)
    service = make_service(store, notifier)

    outcome = service.handle("web", EventKind.CRASH, "exit 137")

    assert outcome.alerted is False
    assert outcome.reason == "delivery-failed"
    assert store.alerts == []
    assert len(store.events) == 1


def test_message_contains_the_title_and_detail() -> None:
    store, notifier = FakeStore(), FakeNotifier()
    service = make_service(store, notifier)

    service.handle("web", EventKind.OOM, "killed after exceeding memory limit")

    message = notifier.messages[0]
    assert "CONTAINER KILLED" in message
    assert "web" in message
    assert "memory limit" in message


def test_recent_logs_are_appended() -> None:
    store, notifier = FakeStore(), FakeNotifier()
    docker = FakeDocker(logs={"web": ["line one", "ERROR line two"]})
    service = make_service(store, notifier, docker)

    service.handle("web", EventKind.CRASH, "exit 137")

    assert "ERROR line two" in notifier.messages[0]


def test_unavailable_logs_do_not_break_the_alert() -> None:
    store, notifier = FakeStore(), FakeNotifier()
    docker = FakeDocker()
    docker.read_logs = _raise_on_read
    service = make_service(store, notifier, docker)

    outcome = service.handle("web", EventKind.CRASH, "exit 137")

    assert outcome.alerted is True
    assert "log unavailable" in notifier.messages[0]


def test_message_never_leaks_a_token() -> None:
    store, notifier = FakeStore(), FakeNotifier()
    docker = FakeDocker(logs={"web": ["export TG_TOKEN=1234567890:abcdefghijklmnopqrstuvwxyz"]})
    service = make_service(store, notifier, docker)

    service.handle("web", EventKind.CRASH, "exit 137")

    assert "abcdefghijklmnopqrstuvwxyz" not in notifier.messages[0]


def test_a_failed_channel_is_queued_while_another_succeeds() -> None:
    store, notifier = FakeStore(), FakeNotifier()
    notifier.channel_results = {"test": True}
    notifier.channels = lambda: ["telegram", "discord"]  # type: ignore[method-assign]
    notifier.send_all = lambda message, channels=None: [  # type: ignore[method-assign]
        NotificationResult(True, "telegram"),
        NotificationResult(False, "discord"),
    ]
    service = make_service(store, notifier)

    outcome = service.handle("web", EventKind.CRASH, "exit 137")

    assert outcome.alerted is True
    assert [item["channel"] for item in store.notifications] == ["discord"]


def test_a_queued_notification_is_retried_without_cooldown() -> None:
    store, notifier = FakeStore(), FakeNotifier(succeed=False)
    service = make_service(store, notifier)
    service.handle("web", EventKind.CRASH, "exit 137")
    store.notifications[0]["due_at"] = 0
    notifier.succeed = True

    assert service.retry_notifications() == 1
    assert store.notifications == []
    assert len(store.alerts) == 1


def test_a_pending_channel_is_not_sent_again_before_its_retry() -> None:
    store, notifier = FakeStore(), FakeNotifier(succeed=False)
    service = make_service(store, notifier)
    service.handle("web", EventKind.CRASH, "exit 137")
    notifier.messages.clear()

    outcome = service.handle("web", EventKind.CRASH, "exit 137")

    assert outcome.reason == "cooldown"
    assert notifier.messages == []
    assert len(store.notifications) == 1
