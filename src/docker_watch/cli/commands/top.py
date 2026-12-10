"""``dwatch top`` - the live resource dashboard."""

from __future__ import annotations

import typer

from docker_watch.cli.common import require_docker
from docker_watch.ui.dashboard import run_top


def top(
    interval: float = typer.Option(2.0, "--interval", "-i", help="Refresh interval in seconds."),
    limit: float = typer.Option(80.0, "--limit", "-l", help="Threshold percentage for colouring."),
) -> None:
    """Show a live dashboard of container resource usage."""
    require_docker()
    run_top(interval=interval, limit=limit)
