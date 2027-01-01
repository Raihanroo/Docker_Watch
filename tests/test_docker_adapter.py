"""Tests for the Docker adapter.

The Docker SDK is replaced with fakes so the adapter logic is exercised
without a running engine.
"""

from __future__ import annotations

import threading
from typing import Any

import pytest
from docker.errors import DockerException

from docker_watch.adapters import docker_adapter
from docker_watch.adapters.docker_adapter import DockerAdapter, DockerUnavailableError
from docker_watch.domain.models import ContainerState, EventKind, HealthStatus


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
        self.attrs = {
            "State": {
                "Status": status,
                "ExitCode": 0,
                "Health": {"Status": health} if health else {},
            }
        }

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

    def list(self, **kwargs: Any) -> list[FakeState]:
        """Return the configured containers."""
        del kwargs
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


def test_container_stats_are_collected_in_parallel() -> None:
    entered = threading.Barrier(2)

    class Blocking(FakeState):
        def stats(self, stream: bool = False) -> dict[str, Any]:
            """Wait until both requests are active to prove parallel collection."""
            del stream
            entered.wait(timeout=2)
            return self._stats

    adapter = DockerAdapter(client=FakeClient([Blocking("web"), Blocking("api")]))

    stats = adapter.list_stats()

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


def test_existing_crashes_are_reconciled() -> None:
    crashed = FakeState("web", status="exited", health=None)
    crashed.attrs["State"]["ExitCode"] = 137
    adapter = DockerAdapter(client=FakeClient([crashed]))

    problems = adapter.list_problem_events()

    assert len(problems) == 1
    assert problems[0].kind is EventKind.CRASH
    assert problems[0].exit_code == 137


def test_existing_unhealthy_containers_are_reconciled() -> None:
    adapter = DockerAdapter(client=FakeClient([FakeState("web", health="unhealthy")]))

    problems = adapter.list_problem_events()

    assert [problem.kind for problem in problems] == [EventKind.UNHEALTHY]


def test_clean_containers_are_not_reconciled() -> None:
    adapter = DockerAdapter(client=FakeClient([FakeState("web")]))

    assert adapter.list_problem_events() == []


def test_a_broken_container_is_skipped_during_reconciliation() -> None:
    class Broken(FakeState):
        def reload(self) -> None:
            """Fail as happens when a container vanishes."""
            raise RuntimeError("container gone")

    adapter = DockerAdapter(client=FakeClient([Broken("gone"), FakeState("web")]))

    assert adapter.list_problem_events() == []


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


def test_the_adapter_reports_a_friendly_error_when_the_engine_is_unreachable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A missing Docker daemon must raise a readable error, not a raw SDK one."""

    def failing_from_env() -> Any:
        """Pretend the Docker daemon cannot be reached."""
        raise DockerException("cannot connect")

    monkeypatch.setattr(docker_adapter, "from_env", failing_from_env)

    adapter = DockerAdapter()

    with pytest.raises(DockerUnavailableError) as excinfo:
        adapter._get_client()

    message = str(excinfo.value)
    assert "Cannot reach the Docker daemon" in message
    assert "docker group" in message


def test_is_available_is_false_when_the_engine_is_unreachable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unreachable engine must be reported as unavailable, not raise."""

    def failing_from_env() -> Any:
        """Pretend the Docker daemon cannot be reached."""
        raise DockerException("cannot connect")

    monkeypatch.setattr(docker_adapter, "from_env", failing_from_env)

    assert DockerAdapter().is_available() is False


def test_stream_logs_yields_only_non_empty_lines() -> None:
    """Blank chunks are skipped and each line is yielded on its own."""

    class StreamContainer(FakeState):
        def logs(self, **kwargs: Any) -> list[bytes]:
            """Return a fixed chunk stream."""
            del kwargs
            return [b"first\n", b"\n", b"second\n"]

    class StreamCollection(FakeContainerCollection):
        def get(self, name: str) -> StreamContainer:
            """Return the streaming container."""
            del name
            return StreamContainer()

    class StreamClient(FakeClient):
        def __init__(self) -> None:
            super().__init__([])
            self.containers = StreamCollection([])

    adapter = DockerAdapter(client=StreamClient())

    assert list(adapter.stream_logs("web")) == ["first", "second"]


def test_stream_events_yields_only_dict_events() -> None:
    """Non-dict events from the SDK are ignored."""

    class EventClient(FakeClient):
        def __init__(self) -> None:
            super().__init__([])

        def events(self, **kwargs: Any) -> list[Any]:
            """Return a mixed event stream."""
            del kwargs
            return [{"Action": "die"}, "not-a-dict", {"Action": "oom"}]

    adapter = DockerAdapter(client=EventClient())

    assert list(adapter.stream_events()) == [{"Action": "die"}, {"Action": "oom"}]


def test_restart_calls_the_container_restart() -> None:
    """The restart command reaches the underlying container."""
    restarted: list[str] = []

    class RestartContainer(FakeState):
        def restart(self) -> None:
            """Record the restart."""
            restarted.append("web")

    class RestartCollection(FakeContainerCollection):
        def get(self, name: str) -> RestartContainer:
            """Return the container to restart."""
            del name
            return RestartContainer()

    class RestartClient(FakeClient):
        def __init__(self) -> None:
            super().__init__([])
            self.containers = RestartCollection([])

    DockerAdapter(client=RestartClient()).restart("web")

    assert restarted == ["web"]


def test_the_dangling_audit_helpers_filter_by_the_dangling_flag() -> None:
    """Images and volumes are requested with the dangling filter applied."""
    image_filters: list[dict[str, Any]] = []
    volume_filters: list[dict[str, Any]] = []

    class FakeImages:
        def list(self, **kwargs: Any) -> list[str]:
            """Record the image filters."""
            image_filters.append(kwargs.get("filters", {}))
            return ["dangling-image"]

    class FakeVolumes:
        def list(self, **kwargs: Any) -> list[str]:
            """Record the volume filters."""
            volume_filters.append(kwargs.get("filters", {}))
            return ["dangling-volume"]

    class AuditClient(FakeClient):
        def __init__(self) -> None:
            super().__init__([])
            self.images = FakeImages()
            self.volumes = FakeVolumes()

    adapter = DockerAdapter(client=AuditClient())

    assert adapter.list_dangling_images() == ["dangling-image"]
    assert adapter.list_dangling_volumes() == ["dangling-volume"]
    assert image_filters == [{"dangling": True}]
    assert volume_filters == [{"dangling": True}]


def test_a_container_that_vanishes_is_skipped_during_stats_collection() -> None:
    """A container that errors mid-collection must not break the whole snapshot."""

    class VanishingContainer(FakeState):
        def stats(self, **kwargs: Any) -> dict[str, Any]:
            """Pretend the container disappeared."""
            del kwargs
            raise RuntimeError("no such container")

    class VanishingCollection(FakeContainerCollection):
        def list(self, **kwargs: Any) -> list[Any]:
            """Return a container that will vanish."""
            del kwargs
            return [VanishingContainer()]

    class VanishingClient(FakeClient):
        def __init__(self) -> None:
            super().__init__([])
            self.containers = VanishingCollection([])

    assert DockerAdapter(client=VanishingClient()).list_stats() == []
