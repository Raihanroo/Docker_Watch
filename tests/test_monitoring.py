"""Tests for the monitoring use-case."""

from __future__ import annotations

from tests.conftest import FakeDocker

from docker_watch.application.monitoring import Monitor
from docker_watch.domain.models import ContainerStat, ContainerState, HealthStatus, Threshold


def make_stat(name: str, cpu: float, memory: float) -> ContainerStat:
    """Build a container statistic for the tests."""
    return ContainerStat(
        name=name,
        id="id",
        state=ContainerState.RUNNING,
        health=HealthStatus.HEALTHY,
        cpu_percent=cpu,
        memory_mb=100.0,
        memory_percent=memory,
        network_rx_bytes=0,
        network_tx_bytes=0,
    )


def test_snapshot_reports_breaching_containers() -> None:
    docker = FakeDocker(stats=[make_stat("web", 95.0, 10.0), make_stat("api", 5.0, 10.0)])
    monitor = Monitor(docker, Threshold())

    snapshot = monitor.snapshot()

    assert len(snapshot.stats) == 2
    assert len(snapshot.breaches) == 1
    assert snapshot.breaches[0].container == "web"


def test_snapshot_of_no_containers_is_empty() -> None:
    snapshot = Monitor(FakeDocker(), Threshold()).snapshot()
    assert snapshot.stats == []
    assert snapshot.breaches == []


def test_totals_are_summed() -> None:
    docker = FakeDocker(stats=[make_stat("a", 10.0, 20.0), make_stat("b", 30.0, 40.0)])
    snapshot = Monitor(docker, Threshold()).snapshot()

    assert snapshot.total_cpu_percent == 40.0
    assert snapshot.total_memory_mb == 200.0


def test_custom_thresholds_are_applied() -> None:
    docker = FakeDocker(stats=[make_stat("web", 50.0, 10.0)])
    monitor = Monitor(docker, Threshold(cpu_percent=40.0))

    assert len(monitor.snapshot().breaches) == 1
