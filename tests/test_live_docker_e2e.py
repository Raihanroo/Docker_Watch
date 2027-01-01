"""Opt-in end-to-end tests against a real Docker daemon.

Run with ``DWATCH_LIVE_DOCKER=1 pytest -m live_docker``. The tests create and
remove only containers carrying the ``dwatch-e2e`` label.
"""

from __future__ import annotations

import os
import queue
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from docker import from_env
from docker.errors import DockerException, NotFound

from docker_watch.adapters.docker_adapter import DockerAdapter
from docker_watch.application.audit import audit_containers
from docker_watch.application.log_scan import LogScanner
from docker_watch.application.monitoring import Monitor
from docker_watch.domain.models import ContainerState, EventKind, HealthStatus, Threshold

pytestmark = pytest.mark.live_docker

IMAGE = os.environ.get("DWATCH_E2E_IMAGE", "alpine:3.20")
PREFIX = "dwatch-e2e"


def _docker_client() -> object:
    """Return a connected Docker client or skip the live suite."""
    if os.environ.get("DWATCH_LIVE_DOCKER") != "1":
        pytest.skip("set DWATCH_LIVE_DOCKER=1 to run live Docker tests")
    try:
        client = from_env()
        client.ping()
    except DockerException as exc:
        pytest.skip(f"Docker daemon is unavailable: {exc}")
    return client


@pytest.fixture
def docker_client() -> Iterator[object]:
    """Provide a live Docker client and remove leaked test containers."""
    client = _docker_client()
    yield client
    for container in client.containers.list(all=True, filters={"label": "dwatch-e2e=true"}):
        try:
            container.remove(force=True)
        except NotFound:
            continue


def _run(client: object, command: list[str], name: str) -> object:
    """Run one labelled container and return it."""
    return client.containers.run(
        IMAGE,
        command,
        name=f"{PREFIX}-{name}-{int(time.time() * 1000)}",
        detach=True,
        labels={"dwatch-e2e": "true"},
    )


def _wait_for(predicate: object, timeout: float = 20.0) -> bool:
    """Poll a predicate until it becomes true."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.2)
    return False


def test_live_stats_include_a_running_container(docker_client: object) -> None:
    container = _run(docker_client, ["sh", "-c", "sleep 30"], "stats")
    adapter = DockerAdapter(client=docker_client)

    stats = _wait_for(lambda: any(item.name == container.name for item in adapter.list_stats()))

    assert stats is True
    stat = next(item for item in adapter.list_stats() if item.name == container.name)
    assert stat.state is ContainerState.RUNNING
    assert stat.cpu_percent >= 0
    assert stat.memory_mb >= 0


def test_live_threshold_poll_detects_a_real_container(docker_client: object) -> None:
    container = _run(docker_client, ["sh", "-c", "sleep 30"], "threshold")
    monitor = Monitor(DockerAdapter(client=docker_client), Threshold(cpu_percent=0.01))

    snapshot = _wait_for(
        lambda: any(item.name == container.name for item in monitor.snapshot().stats)
    )

    assert snapshot is True
    assert monitor.snapshot().stats


def test_live_error_logs_are_filtered(docker_client: object) -> None:
    container = _run(
        docker_client,
        ["sh", "-c", "echo 'INFO ready'; echo 'ERROR boom'; sleep 30"],
        "logs",
    )
    scanner = LogScanner(DockerAdapter(client=docker_client))

    lines = _wait_for(lambda: bool(scanner.error_lines(container.name, tail=50)))

    assert lines is True
    assert any("ERROR boom" in line for line in scanner.error_lines(container.name, tail=50))


def test_live_event_stream_reports_a_crash(docker_client: object) -> None:
    adapter = DockerAdapter(client=docker_client)
    events: queue.Queue[dict[str, object] | BaseException] = queue.Queue()

    def consume() -> None:
        """Publish adapter events without blocking the test thread."""
        try:
            for raw_event in adapter.stream_events():
                events.put(raw_event)
        except BaseException as exc:  # pragma: no cover - surfaced through the assertion
            events.put(exc)

    threading.Thread(target=consume, daemon=True).start()
    container = _run(docker_client, ["sh", "-c", "exit 7"], "crash")

    container.wait(timeout=20)
    detected = None
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline and detected is None:
        try:
            raw = events.get(timeout=max(deadline - time.monotonic(), 0.1))
        except queue.Empty:
            break
        if isinstance(raw, BaseException):
            raise raw
        name = raw.get("Actor", {}).get("Attributes", {}).get("name")
        if name == container.name and raw.get("Action") == "die":
            detected = raw

    assert detected is not None
    assert detected["Actor"]["Attributes"]["exitCode"] == "7"


def test_live_startup_reconciliation_finds_a_crash(docker_client: object) -> None:
    container = _run(docker_client, ["sh", "-c", "exit 9"], "reconcile")
    container.wait(timeout=20)
    adapter = DockerAdapter(client=docker_client)

    assert _wait_for(
        lambda: any(
            event.container == container.name and event.kind is EventKind.CRASH
            for event in adapter.list_problem_events()
        )
    )


def test_live_unhealthy_container_is_reconciled(docker_client: object) -> None:
    container = docker_client.containers.run(
        IMAGE,
        ["sh", "-c", "sleep 60"],
        name=f"{PREFIX}-health-{int(time.time() * 1000)}",
        detach=True,
        labels={"dwatch-e2e": "true"},
        healthcheck={
            "test": ["CMD-SHELL", "exit 1"],
            "interval": 1_000_000_000,
            "timeout": 1_000_000_000,
            "retries": 1,
            "start_period": 0,
        },
    )
    adapter = DockerAdapter(client=docker_client)

    reconciled = _wait_for(
        lambda: any(
            event.container == container.name and event.kind is EventKind.UNHEALTHY
            for event in adapter.list_problem_events()
        ),
        timeout=30,
    )

    assert reconciled is True
    stat = next(item for item in adapter.list_stats() if item.name == container.name)
    assert stat.health is HealthStatus.UNHEALTHY


def test_live_doctor_audits_the_container(docker_client: object) -> None:
    container = _run(docker_client, ["sh", "-c", "sleep 30"], "doctor")
    adapter = DockerAdapter(client=docker_client)

    findings = _wait_for(
        lambda: any(
            finding.target == container.name
            for finding in audit_containers(adapter.list_containers())
        )
    )

    assert findings is True


def test_live_restart_and_unhealthy_healing(docker_client: object) -> None:
    from docker_watch.application.healing import Healer
    from docker_watch.config.models import Config

    container = _run(docker_client, ["sh", "-c", "sleep 30"], "heal")
    adapter = DockerAdapter(client=docker_client)
    healer = Healer(
        Config(auto_heal=True, heal_delay_seconds=0),
        adapter,
        _NoopStore(),
    )

    outcome = healer.heal(container.name, EventKind.UNHEALTHY)

    assert outcome.restarted is True
    container.reload()
    assert container.status in ("running", "restarting")


class _NoopStore:
    """Minimal event store used by the live healing check."""

    def heal_attempts(self, container: str) -> int:
        """Return no previous attempts."""
        del container
        return 0

    def increment_heal_attempt(self, container: str, timestamp: int) -> int:
        """Return the first attempt."""
        del container, timestamp
        return 1

    def record_event(self, container: str, kind: str, detail: str) -> None:
        """Discard the recorded event."""
        del container, kind, detail


def test_live_history_store_and_runtime_permissions(tmp_path: Path, docker_client: object) -> None:
    from docker_watch.adapters.sqlite_store import SqliteEventStore

    del docker_client
    database = tmp_path / "state" / "history.db"
    store = SqliteEventStore(database)
    store.record_event("web", "crash", "exit 7")

    assert store.count_events() == 1
    if os.name == "posix":
        assert database.stat().st_mode & 0o777 == 0o600
        assert database.parent.stat().st_mode & 0o777 == 0o700
