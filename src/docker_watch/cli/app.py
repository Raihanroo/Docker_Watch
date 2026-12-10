"""Typer application entry point.

This module only wires the commands together. Everything a command does is
delegated to the application, adapter or domain layer.
"""

from __future__ import annotations

import typer

from docker_watch import __version__
from docker_watch.cli.commands import daemon, doctor, history, init, logs, top

app = typer.Typer(
    name="dwatch",
    help="Docker Watch: monitor, alert and auto-heal Docker containers.",
    no_args_is_help=True,
    add_completion=True,
)

app.add_typer(daemon.app, name="daemon", help="Manage the background watcher.")

app.command("top")(top.top)
app.command("logs")(logs.logs)
app.command("doctor")(doctor.doctor)
app.command("history")(history.history)
app.command("init")(init.init)

daemon.app.command("start")(daemon.daemon_start)
daemon.app.command("stop")(daemon.daemon_stop)
daemon.app.command("status")(daemon.daemon_status)
daemon.app.command("run")(daemon.daemon_run)


@app.command()
def version() -> None:
    """Print the installed version."""
    typer.echo(f"dwatch {__version__}")


if __name__ == "__main__":
    app()
