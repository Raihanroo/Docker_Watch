"""Monitoring use-case.

Collects container statistics and reports which thresholds are breached.
"""

from __future__ import annotations

from dataclasses import dataclass

from docker_watch.domain.models import ContainerStat, ThresholdBreach
from docker_watch.domain.stats import detect_breaches
from docker_watch.ports.protocols import DockerPort


@dataclass(frozen=True, slots=True)
class MonitoringSnapshot:
    """A point-in-time view of all containers and their breaches."""

    stats: list[ContainerStat]
    breaches: list[ThresholdBreach]

    @property
    def total_cpu_percent(self) -> float:
        """Return the summed CPU usage across all containers."""
        return round(sum(stat.cpu_percent for stat in self.stats), 2)

    @property
    def total_memory_mb(self) -> float:
        """Return the summed memory usage across all containers."""
        return round(sum(stat.memory_mb for stat in self.stats), 2)


class Monitor:
    """Reads container statistics and evaluates thresholds."""

    def __init__(self, docker: DockerPort, thresholds: object) -> None:
        """Create the monitor for a Docker port and a threshold set."""
        self._docker = docker
        self._thresholds = thresholds

    def snapshot(self) -> MonitoringSnapshot:
        """Return the current statistics together with any breaches."""
        stats = self._docker.list_stats()
        breaches: list[ThresholdBreach] = []

        for stat in stats:
            breaches.extend(
                detect_breaches(
                    container=stat.name,
                    cpu_percent=stat.cpu_percent,
                    memory_percent=stat.memory_percent,
                    thresholds=self._thresholds,  # type: ignore[arg-type]
                )
            )

        return MonitoringSnapshot(stats=stats, breaches=breaches)
