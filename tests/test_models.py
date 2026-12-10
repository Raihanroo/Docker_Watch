"""Tests for the domain models and their validation rules."""

from __future__ import annotations

import pytest

from docker_watch.domain.models import (
    AuditFinding,
    ContainerEvent,
    ContainerStat,
    ContainerState,
    EventKind,
    HealthStatus,
    LogLine,
    Severity,
    Threshold,
    ThresholdBreach,
)


def make_stat(**overrides: float) -> ContainerStat:
    """Build a container statistic with optional overrides."""
    values: dict[str, object] = {
        "name": "web",
        "id": "abc",
        "state": ContainerState.RUNNING,
        "health": HealthStatus.HEALTHY,
        "cpu_percent": 10.0,
        "memory_mb": 100.0,
        "memory_percent": 20.0,
        "network_rx_bytes": 10,
        "network_tx_bytes": 20,
    }
    values.update(overrides)
    return ContainerStat(**values)  # type: ignore[arg-type]


def test_negative_cpu_is_rejected() -> None:
    with pytest.raises(ValueError, match="cpu_percent"):
        make_stat(cpu_percent=-1.0)


def test_negative_memory_is_rejected() -> None:
    with pytest.raises(ValueError, match="memory_mb"):
        make_stat(memory_mb=-1.0)


def test_memory_percent_above_the_maximum_is_rejected() -> None:
    with pytest.raises(ValueError, match="memory_percent"):
        make_stat(memory_percent=101.0)


def test_negative_memory_percent_is_rejected() -> None:
    with pytest.raises(ValueError, match="memory_percent"):
        make_stat(memory_percent=-1.0)


def test_negative_network_counters_are_rejected() -> None:
    with pytest.raises(ValueError, match="network"):
        make_stat(network_rx_bytes=-1)


def test_a_healthy_container_is_healthy() -> None:
    stat = make_stat(health=HealthStatus.HEALTHY)
    assert stat.is_healthy is True
    assert stat.is_unhealthy is False


def test_an_unhealthy_container_is_unhealthy() -> None:
    stat = make_stat(health=HealthStatus.UNHEALTHY)
    assert stat.is_unhealthy is True
    assert stat.is_healthy is False


def test_the_total_network_bytes_are_summed() -> None:
    assert make_stat().total_network_bytes == 30


def test_a_threshold_out_of_range_is_rejected() -> None:
    with pytest.raises(ValueError, match="cpu_percent"):
        Threshold(cpu_percent=0.0)
    with pytest.raises(ValueError, match="cpu_percent"):
        Threshold(cpu_percent=101.0)
    with pytest.raises(ValueError, match="memory_percent"):
        Threshold(memory_percent=0.0)


def test_a_crash_breach_is_critical() -> None:
    breach = ThresholdBreach("web", EventKind.CRASH, 1.0, 2.0, "detail")
    assert breach.severity is Severity.CRIT


def test_an_oom_breach_is_critical() -> None:
    breach = ThresholdBreach("web", EventKind.OOM, 1.0, 2.0, "detail")
    assert breach.severity is Severity.CRIT


def test_an_unhealthy_breach_is_a_warning() -> None:
    breach = ThresholdBreach("web", EventKind.UNHEALTHY, 1.0, 2.0, "detail")
    assert breach.severity is Severity.WARN


def test_a_cpu_breach_is_informational() -> None:
    breach = ThresholdBreach("web", EventKind.HIGH_CPU, 1.0, 2.0, "detail")
    assert breach.severity is Severity.INFO


def test_a_log_line_knows_whether_it_is_an_error() -> None:
    assert LogLine("2026-01-01", "ERROR boom").is_error is True
    assert LogLine("2026-01-01", "INFO fine").is_error is False


def test_an_audit_finding_keeps_its_fields() -> None:
    finding = AuditFinding(Severity.WARN, "web", "message")
    assert finding.severity is Severity.WARN
    assert finding.target == "web"
    assert finding.message == "message"


def test_a_container_event_defaults_to_no_attributes() -> None:
    event = ContainerEvent("web", EventKind.CRASH, "exit 137")
    assert event.exit_code is None
    assert event.attributes == {}
