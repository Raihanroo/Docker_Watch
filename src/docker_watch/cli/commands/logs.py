"""``dwatch logs`` - error-only log filtering."""

from __future__ import annotations

import typer

from docker_watch.application.log_scan import LogScanner
from docker_watch.cli.common import fail, require_docker


def logs(
    container: str = typer.Argument(..., help="Name of the container."),
    errors: bool = typer.Option(True, "--errors/--all", help="Only show error lines."),
    follow: bool = typer.Option(False, "--follow", "-f", help="Stream new lines as they arrive."),
    tail: int = typer.Option(500, "--tail", "-n", help="Number of lines to read."),
) -> None:
    """Show the log lines of a container, optionally only the errors."""
    docker = require_docker()
    scanner = LogScanner(docker)

    try:
        if follow:
            lines = scanner.follow_errors(container) if errors else docker.stream_logs(container)
            for line in lines:
                typer.echo(line)
            return

        history = (
            scanner.error_lines(container, tail=tail)
            if errors
            else docker.read_logs(container, tail=tail)
        )

        if not history:
            typer.echo("No matching log lines found.")
            return

        for line in history:
            typer.echo(line)
    except Exception as exc:
        fail(str(exc))
