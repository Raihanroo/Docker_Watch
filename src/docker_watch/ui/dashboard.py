"""Live dashboard rendering."""

from __future__ import annotations

import time

from rich.console import Console
from rich.live import Live
from rich.table import Table

from docker_watch.adapters.docker_adapter import DockerAdapter
from docker_watch.domain.models import ContainerStat, HealthStatus
from docker_watch.domain.stats import format_bytes


def _usage_style(value: float, limit: float) -> str:
    """Return the colour for a usage value against a limit."""
    return "red" if value >= limit else "green"


def _health_style(health: HealthStatus) -> str:
    """Return the colour for a health status."""
    if health is HealthStatus.HEALTHY:
        return "green"
    if health is HealthStatus.UNHEALTHY:
        return "bold red"
    if health is HealthStatus.STARTING:
        return "yellow"
    return "white"


def build_table(stats: list[ContainerStat], limit: float) -> Table:
    """Build the dashboard table for a set of container statistics."""
    table = Table(title="Docker Watch", expand=True)
    for column in ("Container", "Status", "Health", "CPU %", "Mem MB", "Mem %", "Net RX/TX"):
        table.add_column(column)

    for stat in sorted(stats, key=lambda item: item.cpu_percent, reverse=True):
        table.add_row(
            stat.name,
            stat.state.value,
            f"[{_health_style(stat.health)}]{stat.health.value}[/]",
            f"[{_usage_style(stat.cpu_percent, limit)}]{stat.cpu_percent:.1f}[/]",
            f"{stat.memory_mb:.0f}",
            f"[{_usage_style(stat.memory_percent, limit)}]{stat.memory_percent:.1f}[/]",
            f"{format_bytes(stat.network_rx_bytes)} / {format_bytes(stat.network_tx_bytes)}",
        )

    return table


def run_top(interval: float = 2.0, limit: float = 80.0) -> None:
    """Run the live dashboard until interrupted."""
    console = Console()
    adapter = DockerAdapter()

    try:
        with Live(console=console, refresh_per_second=4, screen=False) as live:
            while True:
                try:
                    live.update(build_table(adapter.list_stats(), limit))
                except Exception:
                    live.update(build_table([], limit))
                time.sleep(max(interval, 0.5))
    except KeyboardInterrupt:
        console.print("\nStopped.")
