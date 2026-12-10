"""Tests for the Docker adapter.

The Docker SDK is replaced with fakes so the adapter logic is exercised
without a running engine.
"""

from __future__ import annotations

from typing import Any

import pytest

from docker_watch.adapters.docker_adapter import DockerAdapter
from docker_watch.domain.models import ContainerState, HealthStatus


class FakeState:
    """Stands in for a Docker container object."""

    def __init__(
        self,
        name: str = "web",
        status: str = "running",
        health: str | None = "healthy",
        stats: dict[str, Any] | None = None,
    ) -> None:
        self.name = name
        self.short_id = "abc123"
        self.status = status
        self._stats = stats or {}
        self.attrs = {"State": {"Health": {"Status": health} if health else {}}}

    def stats(self, stream: bool = False) -> dict[str, Any]:
        """Return the configured stats payload."""
        del stream
        return self._stats

    def reload(self) -> None:
        """Accept the reload call."""


class FakeContainerCollection:
    """Stands in for client.containers."""

    def __init__(self, containers: list[FakeState]) -> None:
        self._containers = containers

    def list(self) -> list[FakeState]:
        """Return the configured containers."""
        return self._containers


class FakeClient:
    """Stands in for the Docker client."""

    def __init__(self, containers: list[FakeState] | None = None) -> None:
        self.containers = FakeContainerCollection(containers or [])

    def ping(self) -> bool:
        """Report the engine as reachable."""
        return True


def make_stats_payload(cpu_total: int = 200, system_total: int = 10_000) -> dict[str, Any]:
    """Return a stats payload with the given counters."""
    return {
        "cpu_stats": {
            "cpu_usage": {"total_usage": cpu_total},
            "system_cpu_usage": system_total,
            "online_cpus": 2,
        },
        "precpu_stats": {
            "cpu_usage": {"total_usage": 100},
            "system_cpu_usage": 5_000,
        },
        "memory_stats": {
            "usage": 100 * 1024 * 1024,
            "limit": 1000 * 1024 * 1024,
            "stats": {"inactive_file": 0},
        },
        "networks": {"eth0": {"rx_bytes": 10, "tx_bytes": 20}},
    }


def test_list_stats_returns_one_entry_per_container() -> None:
    client = FakeClient([FakeState("web"), FakeState("api")])
    adapter = DockerAdapter(client=client)

    stats = adapter.list_stats()

    assert len(stats) == 2
    assert {stat.name for stat in stats} == {"web", "api"}


def test_stats_carry_the_calculated_values() -> None:
    client = FakeClient([FakeState("web", stats=make_stats_payload())])
    adapter = DockerAdapter(client=client)

    stat = adapter.list_stats()[0]

    assert stat.cpu_percent == pytest.approx(4.0)
    assert stat.memory_mb == pytest.approx(100.0)
    assert stat.memory_percent == pytest.approx(10.0)
    assert stat.network_rx_bytes == 10
    assert stat.network_tx_bytes == 20


def test_health_status_is_mapped() -> None:
    client = FakeClient([FakeState("web", health="unhealthy")])
    adapter = DockerAdapter(client=client)

    stat = adapter.list_stats()[0]

    assert stat.health is HealthStatus.UNHEALTHY
    assert stat.is_unhealthy is True


def test_missing_healthcheck_maps_to_none() -> None:
    client = FakeClient([FakeState("web", health=None)])
    adapter = DockerAdapter(client=client)

    assert adapter.list_stats()[0].health is HealthStatus.NONE


def test_container_state_is_mapped() -> None:
    client = FakeClient([FakeState("web", status="exited")])
    adapter = DockerAdapter(client=client)

    assert adapter.list_stats()[0].state is ContainerState.EXITED


def test_unknown_state_maps_to_unknown() -> None:
    client = FakeClient([FakeState("web", status="weird")])
    adapter = DockerAdapter(client=client)

    assert adapter.list_stats()[0].state is ContainerState.UNKNOWN


def test_a_failing_container_is_skipped() -> None:
    class Broken(FakeState):
        def stats(self, stream: bool = False) -> dict[str, Any]:
            """Always fail, as happens when a container vanishes."""
            del stream
            raise RuntimeError("container gone")

    client = FakeClient([Broken("gone"), FakeState("web")])
    adapter = DockerAdapter(client=client)

    stats = adapter.list_stats()

    assert [stat.name for stat in stats] == ["web"]


def test_no_containers_yields_no_stats() -> None:
    adapter = DockerAdapter(client=FakeClient([]))
    assert adapter.list_stats() == []


def test_is_available_is_true_for_a_reachable_client() -> None:
    assert DockerAdapter(client=FakeClient()).is_available() is True


def test_is_available_is_false_when_ping_fails() -> None:
    class Broken(FakeClient):
        def ping(self) -> bool:
            """Always fail."""
            raise RuntimeError("no daemon")

    assert DockerAdapter(client=Broken()).is_available() is False


def test_read_logs_decodes_bytes() -> None:
    class LogsContainer(FakeState):
        def logs(self, **kwargs: Any) -> bytes:
            """Return a fixed log payload."""
            del kwargs
            return b"line one\nline two"

    class LogsCollection(FakeContainerCollection):
        def get(self, name: str) -> LogsContainer:
            """Return the log container."""
            del name
            return LogsContainer()

    class LogsClient(FakeClient):
        def __init__(self) -> None:
            super().__init__([])
            self.containers = LogsCollection([])

    adapter = DockerAdapter(client=LogsClient())

    assert adapter.read_logs("web", tail=10) == ["line one", "line two"]
