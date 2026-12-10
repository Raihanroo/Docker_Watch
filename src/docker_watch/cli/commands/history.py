"""``dwatch history`` - the event report."""

from __future__ import annotations

import datetime
import time

import typer

from docker_watch.adapters.sqlite_store import SqliteEventStore
from docker_watch.config.models import home_dir
from docker_watch.ui.tables import render_history

SECONDS_PER_DAY = 86400


def history(
    days: int = typer.Option(1, "--days", "-d", help="How many days to report on."),
) -> None:
    """Show the crashes and resource spikes recorded in the last N days."""
    store = SqliteEventStore(home_dir() / "history.db")
    cutoff = int(time.time()) - days * SECONDS_PER_DAY
    rows = store.events_since(cutoff)

    for row in rows:
        moment = datetime.datetime.fromtimestamp(row["ts"], tz=datetime.timezone.utc)
        row["when"] = moment.strftime("%Y-%m-%d %H:%M:%S UTC")

    render_history(rows, days)
