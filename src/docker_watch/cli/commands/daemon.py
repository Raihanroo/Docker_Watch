"""``dwatch daemon`` - manage the background watcher."""

from __future__ import annotations

import typer

from docker_watch.daemon import lifecycle
from docker_watch.daemon.worker import build_daemon, configure_logging

app = typer.Typer(help="Manage the background watcher.")


def daemon_start() -> None:
    """Start the background daemon."""
    started, message = lifecycle.start_daemon()
    typer.echo(message)
    if not started:
        raise typer.Exit(code=1)


def daemon_stop() -> None:
    """Stop the background daemon."""
    stopped, message = lifecycle.stop_daemon()
    typer.echo(message)
    if not stopped:
        raise typer.Exit(code=1)


def daemon_status() -> None:
    """Show whether the background daemon is running."""
    typer.echo(lifecycle.daemon_status())


def daemon_run() -> None:
    """Run the daemon in the foreground, for use with systemd or during debugging."""
    configure_logging()
    build_daemon().run()
