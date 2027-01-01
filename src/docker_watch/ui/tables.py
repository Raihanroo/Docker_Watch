"""Static Rich tables for the audit and history reports."""

from __future__ import annotations

from typing import Any

from rich.console import Console
from rich.table import Table

from docker_watch.domain.models import AuditFinding, Severity

SEVERITY_STYLES: dict[str, str] = {
    Severity.CRIT.value: "bold red",
    Severity.WARN.value: "yellow",
    Severity.INFO.value: "cyan",
}


def render_audit(findings: list[AuditFinding]) -> None:
    """Render the audit findings as a table."""
    table = Table(title="dwatch doctor", show_lines=False)
    table.add_column("Severity", style="bold", no_wrap=True)
    table.add_column("Target", no_wrap=True)
    table.add_column("Finding")

    if not findings:
        table.add_row("[green]ok[/green]", "-", "No problems found.")
    else:
        for finding in findings:
            style = SEVERITY_STYLES.get(finding.severity.value, "white")
            table.add_row(f"[{style}]{finding.severity.value}[/]", finding.target, finding.message)

    Console().print(table)


def render_history(rows: list[dict[str, Any]], days: int, limit: int | None = None) -> None:
    """Render the recorded events as a table."""
    table = Table(title=f"History (last {days} day(s))")
    table.add_column("Time", no_wrap=True)
    table.add_column("Container", no_wrap=True)
    table.add_column("Event", no_wrap=True)
    table.add_column("Detail")

    if not rows:
        table.add_row("-", "-", "-", "No events recorded in this period.")
    else:
        for row in rows:
            table.add_row(
                str(row.get("when", "")),
                str(row.get("container", "")),
                str(row.get("kind", "")),
                str(row.get("detail", "")),
            )
    if limit is not None and len(rows) >= limit:
        table.caption = (
            f"Showing the newest {limit} events. Narrow the period or filters to see more."
        )

    Console().print(table)
