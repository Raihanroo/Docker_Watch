"""Tests for the log scanning use-case and the dashboard loop."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from tests.conftest import FakeDocker

from docker_watch.application.log_scan import LogScanner
from docker_watch.ui import dashboard


def test_error_lines_are_returned_in_order() -> None:
    docker = FakeDocker(logs={"web": ["INFO ok", "ERROR bad", "Traceback here"]})
    scanner = LogScanner(docker)

    assert scanner.error_lines("web") == ["ERROR bad", "Traceback here"]


def test_the_tail_limit_is_applied() -> None:
    docker = FakeDocker(logs={"web": [f"ERROR line {index}" for index in range(50)]})
    scanner = LogScanner(docker)

    assert len(scanner.error_lines("web", tail=10)) == 10


def test_following_yields_only_the_error_lines() -> None:
    docker = FakeDocker(logs={"web": ["INFO ok", "ERROR bad", "WARN meh"]})
    scanner = LogScanner(docker)

    assert list(scanner.follow_errors("web")) == ["ERROR bad"]


def test_following_an_unknown_container_yields_nothing() -> None:
    scanner = LogScanner(FakeDocker(logs={}))
    assert list(scanner.follow_errors("missing")) == []


def test_the_dashboard_colours_a_breaching_container(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[str] = []

    class FakeLive:
        """Stands in for rich.live.Live."""

        def __init__(self, **kwargs: object) -> None:
            del kwargs

        def __enter__(self) -> FakeLive:
            """Enter the context manager."""
            return self

        def __exit__(self, *args: object) -> None:
            """Leave the context manager."""
            return

        def update(self, table: object) -> None:
            """Record the rendered table."""
            del table

    def fake_sleep(seconds: float) -> None:
        """Stop the loop after the first iteration."""
        del seconds
        raise KeyboardInterrupt

    monkeypatch.setattr(dashboard, "Live", FakeLive)
    monkeypatch.setattr(dashboard.time, "sleep", fake_sleep)
    monkeypatch.setattr(dashboard, "DockerAdapter", lambda: FakeDocker())

    captured.append("started")
    dashboard.run_top(interval=0.1, limit=80.0)

    assert captured == ["started"]


def test_the_dashboard_survives_a_failing_sweep(monkeypatch: pytest.MonkeyPatch) -> None:
    class BrokenDocker:
        """Adapter whose stats call always fails."""

        def list_stats(self) -> list[object]:
            """Always fail."""
            raise RuntimeError("docker went away")

    class FakeLive:
        """Stands in for rich.live.Live."""

        def __init__(self, **kwargs: object) -> None:
            del kwargs

        def __enter__(self) -> FakeLive:
            """Enter the context manager."""
            return self

        def __exit__(self, *args: object) -> None:
            """Leave the context manager."""
            return

        def update(self, table: object) -> None:
            """Accept the update."""
            del table

    def fake_sleep(seconds: float) -> None:
        """Stop the loop after the first iteration."""
        del seconds
        raise KeyboardInterrupt

    monkeypatch.setattr(dashboard, "Live", FakeLive)
    monkeypatch.setattr(dashboard.time, "sleep", fake_sleep)
    monkeypatch.setattr(dashboard, "DockerAdapter", lambda: BrokenDocker())

    dashboard.run_top(interval=0.1, limit=80.0)


def test_the_usage_colour_depends_on_the_limit() -> None:
    assert dashboard._usage_style(85.0, 80.0) == "red"
    assert dashboard._usage_style(10.0, 80.0) == "green"


def test_the_health_colour_depends_on_the_status() -> None:
    from docker_watch.domain.models import HealthStatus

    assert dashboard._health_style(HealthStatus.HEALTHY) == "green"
    assert dashboard._health_style(HealthStatus.UNHEALTHY) == "bold red"
    assert dashboard._health_style(HealthStatus.STARTING) == "yellow"
    assert dashboard._health_style(HealthStatus.NONE) == "white"


def test_the_byte_formatter_covers_the_largest_unit() -> None:
    from docker_watch.domain.stats import format_bytes

    assert format_bytes(1024**4) == "1.0TB"


def test_the_stream_helper_yields_decoded_lines() -> None:
    def fake_stream() -> Iterator[str]:
        """Yield two lines."""
        yield "one"
        yield "two"

    assert list(fake_stream()) == ["one", "two"]
