"""Tests for the auto-heal rules."""

from __future__ import annotations

from tests.conftest import FakeDocker, FakeStore

from docker_watch.application.healing import Healer
from docker_watch.config.models import Config
from docker_watch.domain.models import EventKind


def make_healer(
    docker: FakeDocker,
    store: FakeStore,
    auto_heal: bool = True,
    max_restarts: int = 3,
) -> Healer:
    """Build a healer with the given collaborators."""
    config = Config(auto_heal=auto_heal, max_restarts=max_restarts, heal_delay_seconds=0)
    return Healer(config, docker, store)


def test_nothing_happens_when_auto_heal_is_off() -> None:
    docker, store = FakeDocker(), FakeStore()
    healer = make_healer(docker, store, auto_heal=False)

    outcome = healer.heal("web", EventKind.CRASH)

    assert outcome.restarted is False
    assert docker.restarted == []


def test_crash_triggers_a_restart() -> None:
    docker, store = FakeDocker(), FakeStore()
    healer = make_healer(docker, store)

    outcome = healer.heal("web", EventKind.CRASH)

    assert outcome.restarted is True
    assert docker.restarted == ["web"]
    assert outcome.attempt == 1


def test_unhealthy_triggers_a_restart() -> None:
    docker, store = FakeDocker(), FakeStore()
    healer = make_healer(docker, store)

    assert healer.heal("web", EventKind.UNHEALTHY).restarted is True


def test_high_cpu_is_not_healable() -> None:
    docker, store = FakeDocker(), FakeStore()
    healer = make_healer(docker, store)

    outcome = healer.heal("web", EventKind.HIGH_CPU)

    assert outcome.restarted is False
    assert outcome.reason == "not healable"


def test_restart_budget_is_enforced() -> None:
    docker, store = FakeDocker(), FakeStore()
    healer = make_healer(docker, store, max_restarts=2)

    assert healer.heal("web", EventKind.CRASH).restarted is True
    assert healer.heal("web", EventKind.CRASH).restarted is True
    third = healer.heal("web", EventKind.CRASH)

    assert third.restarted is False
    assert "budget" in third.reason
    assert len(docker.restarted) == 2


def test_give_up_is_recorded_in_the_store() -> None:
    docker, store = FakeDocker(), FakeStore()
    healer = make_healer(docker, store, max_restarts=1)

    healer.heal("web", EventKind.CRASH)
    healer.heal("web", EventKind.CRASH)

    assert any(kind == EventKind.HEAL_GIVEUP.value for _, kind, _ in store.events)


def test_budget_is_tracked_per_container() -> None:
    docker, store = FakeDocker(), FakeStore()
    healer = make_healer(docker, store, max_restarts=1)

    assert healer.heal("web", EventKind.CRASH).restarted is True
    assert healer.heal("api", EventKind.CRASH).restarted is True


def test_failed_restart_is_reported() -> None:
    docker, store = FakeDocker(), FakeStore()
    docker.restart_error = RuntimeError("no such container")
    healer = make_healer(docker, store)

    outcome = healer.heal("web", EventKind.CRASH)

    assert outcome.restarted is False
    assert "restart failed" in outcome.reason
