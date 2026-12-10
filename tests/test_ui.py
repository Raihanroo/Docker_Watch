"""Tests for the Rich rendering layer."""

from __future__ import annotations

from docker_watch.domain.models import (
    AuditFinding,
    ContainerStat,
    ContainerState,
    HealthStatus,
    Severity,
)
from docker_watch.ui.dashboard import build_table
from docker_watch.ui.tables import render_audit, render_history


def make_stat(
    name: str = "web",
    cpu: float = 10.0,
    memory: float = 20.0,
    health: HealthStatus = HealthStatus.HEALTHY,
) -> ContainerStat:
    """Build a container statistic for rendering tests."""
    return ContainerStat(
        name=name,
        id="abc",
        state=ContainerState.RUNNING,
        health=health,
        cpu_percent=cpu,
        memory_mb=64.0,
        memory_percent=memory,
        network_rx_bytes=1024,
        network_tx_bytes=2048,
    )


def test_the_dashboard_table_has_a_row_per_container() -> None:
    table = build_table([make_stat("web"), make_stat("api")], limit=80.0)
    assert table.row_count == 2


def test_the_dashboard_sorts_by_cpu_descending() -> None:
    table = build_table([make_stat("low", cpu=1.0), make_stat("high", cpu=90.0)], limit=80.0)
    first_column = table.columns[0]
    assert first_column is not None
    assert list(first_column.cells)[0] == "high"


def test_an_empty_dashboard_has_no_rows() -> None:
    assert build_table([], limit=80.0).row_count == 0


def test_the_audit_renders_a_finding() -> None:
    findings = [
        AuditFinding(severity=Severity.CRIT, target="web", message="Privileged mode enabled")
    ]
    render_audit(findings)


def test_the_audit_renders_an_empty_result() -> None:
    render_audit([])


def test_the_history_renders_rows() -> None:
    rows = [
        {
            "when": "2026-01-01 10:00:00",
            "container": "web",
            "kind": "crash",
            "detail": "exit 137",
        }
    ]
    render_history(rows, days=1)


def test_the_history_renders_an_empty_result() -> None:
    render_history([], days=7)
