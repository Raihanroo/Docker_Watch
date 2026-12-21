"""Regression tests for stops, give-up alerts and reconnecting."""

from __future__ import annotations

from typing import Any

from docker_watch.application.alerting import AlertService
from docker_watch.application.healing import Healer
from docker_watch.config.models import Config
from docker_watch.daemon.worker import Daemon
from tests.conftest import FakeDocker, FakeNotifier, FakeStore


def event(action: str, **extra: str) -> dict[str, Any]:
    """Build an event shaped like the ones Docker emits."""
    return {"Action": action, "Actor": {"Attributes": {"name": "web", **extra}}}


def build(docker: FakeDocker, notifier: FakeNotifier, grace: float = 0.0, **options: Any) -> Daemon:
    """Build a daemon with fake collaborators."""
    config = Config(heal_delay_seconds=0, **options)
    store = FakeStore()
    alerts = AlertService(config, store, notifier, docker)
    return Daemon(
        config, docker, store, alerts, Healer(config, docker, store), stop_grace_seconds=grace
    )


def settle(daemon: Daemon) -> None:
    """Wait for the delayed crash handlers to finish."""
    for timer in list(daemon._pending.values()):
        timer.join()


def test_a_deliberate_stop_is_neither_alerted_nor_healed() -> None:
    for order in (("die", "stop"), ("stop", "die"), ("die", "destroy")):
        docker, notifier = FakeDocker(), FakeNotifier()
        daemon = build(docker, notifier, grace=0.2, auto_heal=True)
        for action in order:
            daemon._process_event(event(action, exitCode="137"))
        settle(daemon)
        assert notifier.messages == []
        assert docker.restarted == []


def test_a_kill_without_a_stop_is_still_a_crash() -> None:
    docker, notifier = FakeDocker(), FakeNotifier()
    daemon = build(docker, notifier, grace=0.05, auto_heal=True)
    daemon._process_event(event("die", exitCode="137"))
    settle(daemon)
    assert len(notifier.messages) == 1
    assert docker.restarted == ["web"]


def test_giving_up_sends_an_alert() -> None:
    notifier = FakeNotifier()
    daemon = build(FakeDocker(), notifier, auto_heal=True, max_restarts=1)
    for _ in range(2):
        daemon._process_event(event("die", exitCode="1"))
    assert "GIVE UP" in notifier.messages[-1]


def test_the_stream_is_reopened_after_it_breaks() -> None:
    class Flaky(FakeDocker):
        calls = 0

        def stream_events(self) -> Any:
            """Fail once, then ask the daemon to stop."""
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("stream closed")
            daemon.request_stop()
            yield from ()

    docker = Flaky()
    daemon = build(docker, FakeNotifier())
    daemon._watch_events()
    assert docker.calls == 2
