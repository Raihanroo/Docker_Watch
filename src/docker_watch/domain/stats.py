"""Pure calculations over Docker stats payloads.

The Docker Engine returns raw counters; these helpers turn them into the
percentages and byte values the rest of the application works with. Keeping
them free of the Docker SDK means they can be tested without Docker running.
"""

from __future__ import annotations

from typing import Any

from docker_watch.domain.models import EventKind, Threshold, ThresholdBreach

StatsPayload = dict[str, Any]

#: Number of bytes in a binary unit.
BYTES_PER_UNIT = 1024.0


def calculate_cpu_percent(stats: StatsPayload) -> float:
    """Compute CPU usage as a percentage of all cores.

    The engine reports cumulative counters. The percentage is derived from the
    delta between the current and the previous sample, scaled by the number of
    online CPUs. A sample without a usable delta yields 0.0.
    """
    cpu_stats = stats.get("cpu_stats") or {}
    precpu_stats = stats.get("precpu_stats") or {}

    cpu_usage = cpu_stats.get("cpu_usage") or {}
    precpu_usage = precpu_stats.get("cpu_usage") or {}

    cpu_delta = cpu_usage.get("total_usage", 0) - precpu_usage.get("total_usage", 0)
    system_delta = cpu_stats.get("system_cpu_usage", 0) - precpu_stats.get("system_cpu_usage", 0)
    online_cpus = cpu_stats.get("online_cpus") or cpu_stats.get("cpu_count") or 1

    if system_delta <= 0 or cpu_delta <= 0:
        return 0.0

    percentage: float = cpu_delta / system_delta * online_cpus * 100.0
    return round(percentage, 2)


def calculate_memory(stats: StatsPayload) -> tuple[float, float]:
    """Return used memory in megabytes and as a percentage of the limit.

    Page cache is subtracted from the reported usage because the kernel can
    reclaim it at any time, so it is not real pressure.
    """
    memory_stats = stats.get("memory_stats") or {}
    usage = memory_stats.get("usage", 0) or 0

    detail = memory_stats.get("stats") or {}
    cache = detail.get("inactive_file")
    if cache is None:
        cache = detail.get("cache", 0)
    used = max(usage - cache, 0)

    limit = memory_stats.get("limit") or 0
    percent = round(used / limit * 100.0, 2) if limit else 0.0

    return round(used / 1024 / 1024, 2), percent


def calculate_network(stats: StatsPayload) -> tuple[int, int]:
    """Return the total received and transmitted byte counts.

    Every network interface is summed so that containers attached to multiple
    networks report their true throughput.
    """
    networks = stats.get("networks") or {}
    received = sum((iface.get("rx_bytes", 0) or 0) for iface in networks.values())
    transmitted = sum((iface.get("tx_bytes", 0) or 0) for iface in networks.values())
    return int(received), int(transmitted)


def detect_breaches(
    container: str,
    cpu_percent: float,
    memory_percent: float,
    thresholds: Threshold,
) -> list[ThresholdBreach]:
    """Return every threshold violation for one container.

    Both limits are evaluated independently, so a container that is hot on
    both CPU and memory produces two distinct breaches.
    """
    breaches: list[ThresholdBreach] = []

    if cpu_percent >= thresholds.cpu_percent:
        breaches.append(
            ThresholdBreach(
                container=container,
                kind=EventKind.HIGH_CPU,
                observed=cpu_percent,
                limit=thresholds.cpu_percent,
                detail=f"CPU {cpu_percent:.1f}% exceeds limit {thresholds.cpu_percent:.1f}%",
            )
        )

    if memory_percent >= thresholds.memory_percent:
        breaches.append(
            ThresholdBreach(
                container=container,
                kind=EventKind.HIGH_MEMORY,
                observed=memory_percent,
                limit=thresholds.memory_percent,
                detail=(
                    f"Memory {memory_percent:.1f}% exceeds limit {thresholds.memory_percent:.1f}%"
                ),
            )
        )

    return breaches


def format_bytes(count: int) -> str:
    """Format a byte count using binary units."""
    value = float(count)
    for unit in ("B", "KB", "MB", "GB"):
        if abs(value) < BYTES_PER_UNIT:
            return f"{value:.1f}{unit}"
        value /= BYTES_PER_UNIT
    return f"{value:.1f}TB"
