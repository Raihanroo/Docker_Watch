"""Tests for the log classification rules."""

from __future__ import annotations

import pytest

from docker_watch.domain.logs import filter_error_lines, is_error_line


@pytest.mark.parametrize(
    "line",
    [
        "2026-01-01 ERROR db down",
        "Traceback (most recent call last):",
        "FATAL something broke",
        "java.lang.Exception: boom",
        "CRITICAL disk full",
        "panic: runtime error",
        "2026-01-01 error lowercase",
        "process killed - out of memory",
    ],
)
def test_error_lines_are_detected(line: str) -> None:
    assert is_error_line(line)


@pytest.mark.parametrize(
    "line",
    [
        "INFO all good",
        "DEBUG starting worker",
        "request finished in 12ms",
        "",
    ],
)
def test_non_error_lines_are_ignored(line: str) -> None:
    assert not is_error_line(line)


def test_structured_error_level_is_detected() -> None:
    assert is_error_line("2026-01-01T00:00:00Z level=error message=broken")
    assert is_error_line("timestamp severity: fatal")


def test_structured_info_level_is_not_an_error() -> None:
    assert not is_error_line("2026-01-01T00:00:00Z level=info message=ok")


def test_filter_preserves_order_and_content() -> None:
    lines = ["INFO ok", "ERROR bad", "WARN meh", "Traceback here"]
    assert filter_error_lines(lines) == ["ERROR bad", "Traceback here"]
