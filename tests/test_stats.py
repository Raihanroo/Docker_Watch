"""Tests for the pure stat calculations."""

from __future__ import annotations

import pytest

from docker_watch.domain.models import Threshold
from docker_watch.domain.stats import (
    calculate_cpu_percent,
    calculate_memory,
    calculate_network,
    detect_breaches,
    format_bytes,
)


def test_cpu_percent_scales_by_core_count() -> None:
    # (100 / 5000) * 2 cores * 100 = 4.0 percent of the two-core host.
    stats = {
        "cpu_stats": {
            "cpu_usage": {"total_usage": 200},
            "system_cpu_usage": 10_000,
            "online_cpus": 2,
        },
        "precpu_stats": {
            "cpu_usage": {"total_usage": 100},
            "system_cpu_usage": 5_000,
        },
    }
    assert calculate_cpu_percent(stats) == pytest.approx(4.0)


def test_cpu_percent_reaches_the_host_capacity() -> None:
    stats = {
        "cpu_stats": {
            "cpu_usage": {"total_usage": 1100},
            "system_cpu_usage": 10_000,
            "online_cpus": 2,
        },
        "precpu_stats": {
            "cpu_usage": {"total_usage": 100},
            "system_cpu_usage": 5_000,
        },
    }
    assert calculate_cpu_percent(stats) == pytest.approx(40.0)


def test_cpu_percent_is_zero_without_delta() -> None:
    assert calculate_cpu_percent({}) == 0.0


def test_cpu_percent_is_zero_when_system_counter_does_not_move() -> None:
    stats = {
        "cpu_stats": {"cpu_usage": {"total_usage": 200}, "system_cpu_usage": 100},
        "precpu_stats": {"cpu_usage": {"total_usage": 100}, "system_cpu_usage": 100},
    }
    assert calculate_cpu_percent(stats) == 0.0


def test_cpu_percent_falls_back_to_cpu_count() -> None:
    stats = {
        "cpu_stats": {
            "cpu_usage": {"total_usage": 500},
            "system_cpu_usage": 10_000,
            "cpu_count": 4,
        },
        "precpu_stats": {
            "cpu_usage": {"total_usage": 100},
            "system_cpu_usage": 5_000,
        },
    }
    assert calculate_cpu_percent(stats) == pytest.approx(32.0)


def test_memory_subtracts_page_cache() -> None:
    stats = {
        "memory_stats": {
            "usage": 300 * 1024 * 1024,
            "limit": 1000 * 1024 * 1024,
            "stats": {"inactive_file": 100 * 1024 * 1024},
        }
    }
    memory_mb, percent = calculate_memory(stats)
    assert round(memory_mb) == 200
    assert round(percent) == 20


def test_memory_falls_back_to_cache_key() -> None:
    stats = {
        "memory_stats": {
            "usage": 200 * 1024 * 1024,
            "limit": 400 * 1024 * 1024,
            "stats": {"cache": 100 * 1024 * 1024},
        }
    }
    memory_mb, percent = calculate_memory(stats)
    assert round(memory_mb) == 100
    assert round(percent) == 25


def test_memory_without_limit_reports_zero_percent() -> None:
    memory_mb, percent = calculate_memory({"memory_stats": {"usage": 1024 * 1024}})
    assert round(memory_mb) == 1
    assert percent == 0.0


def test_network_sums_all_interfaces() -> None:
    stats = {
        "networks": {
            "eth0": {"rx_bytes": 100, "tx_bytes": 200},
            "eth1": {"rx_bytes": 50, "tx_bytes": 25},
        }
    }
    assert calculate_network(stats) == (150, 225)


def test_network_handles_missing_payload() -> None:
    assert calculate_network({}) == (0, 0)


def test_detect_breaches_reports_cpu_and_memory() -> None:
    breaches = detect_breaches("web", cpu_percent=95.0, memory_percent=99.0, thresholds=Threshold())
    assert len(breaches) == 2
    assert {breach.kind.value for breach in breaches} == {"high_cpu", "high_memory"}


def test_detect_breaches_respects_limits() -> None:
    breaches = detect_breaches("web", cpu_percent=10.0, memory_percent=10.0, thresholds=Threshold())
    assert breaches == []


def test_detect_breaches_treats_the_limit_as_inclusive() -> None:
    breaches = detect_breaches("web", cpu_percent=80.0, memory_percent=0.0, thresholds=Threshold())
    assert len(breaches) == 1
    assert breaches[0].kind.value == "high_cpu"


def test_format_bytes_uses_binary_units() -> None:
    assert format_bytes(512) == "512.0B"
    assert format_bytes(1024) == "1.0KB"
    assert format_bytes(1024**3) == "1.0GB"
