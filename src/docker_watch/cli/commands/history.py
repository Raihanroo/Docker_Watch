"""``dwatch history`` - the event report."""

from __future__ import annotations

import datetime
import time

import typer

from docker_watch.adapters.sqlite_store import SqliteEventStore
from docker_watch.cli.common import fail
from docker_watch.config.models import Config, home_dir, load_config
from docker_watch.domain.models import EventKind
from docker_watch.ui.tables import render_history

SECONDS_PER_DAY = 86400


def history(
    days: int = typer.Option(1, "--days", "-d", help="How many days to report on."),
    last_day: bool = typer.Option(False, "--24h", help="Report the last 24 hours."),
    last_week: bool = typer.Option(False, "--7d", help="Report the last 7 days."),
    container: str | None = typer.Option(None, "--container", "-c", help="Only one container."),
    kind: str | None = typer.Option(None, "--kind", "-k", help="Only one event kind."),
) -> None:
    """Show the crashes and resource spikes recorded in the last N days."""
    selected_periods = sum((last_day, last_week))
    if selected_periods > 1:
        fail("choose only one of --24h and --7d")
    if last_day:
        days = 1
    elif last_week:
        days = 7

    if days < 1:
        fail("--days must be at least 1")

    if kind is not None:
        try:
            kind = EventKind(kind).value
        except ValueError:
            supported = ", ".join(event.value for event in EventKind)
            fail(f"--kind must be one of: {supported}")

    try:
        config = load_config()
    except SystemExit:
        # History remains readable even when the current config is invalid.
        config = Config()
    store = SqliteEventStore(
        home_dir() / "history.db",
        retention_days=config.history_retention_days,
        max_rows=config.history_max_rows,
    )
    cutoff = int(time.time()) - days * SECONDS_PER_DAY
    rows = store.events_since(
        cutoff,
        limit=config.history_max_rows,
        container=container,
        kind=kind,
    )

    for row in rows:
        moment = datetime.datetime.fromtimestamp(row["ts"], tz=datetime.timezone.utc)
        row["when"] = moment.strftime("%Y-%m-%d %H:%M:%S UTC")

    render_history(rows, days, config.history_max_rows)
