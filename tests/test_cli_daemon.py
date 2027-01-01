"""CLI command tests for daemon and shared Docker error handling."""

from __future__ import annotations

from typing import Any

import pytest
import typer
from typer.testing import CliRunner

from docker_watch.adapters.docker_adapter import DockerAdapter
from docker_watch.cli import app as app_module
from docker_watch.cli import common
from docker_watch.cli.commands import daemon
from docker_watch.daemon import lifecycle

runner = CliRunner()


def test_daemon_start_failure_exits_non_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lifecycle, "start_daemon", lambda: (False, "Could not start the daemon"))

    result = runner.invoke(app_module.app, ["daemon", "start"])

    assert result.exit_code == 1
    assert "Could not start" in result.stdout


def test_daemon_start_success_prints_the_message(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lifecycle, "start_daemon", lambda: (True, "Daemon started (pid 42)."))

    result = runner.invoke(app_module.app, ["daemon", "start"])

    assert result.exit_code == 0
    assert "Daemon started" in result.stdout


def test_daemon_stop_failure_exits_non_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lifecycle, "stop_daemon", lambda: (False, "Daemon is not running."))

    result = runner.invoke(app_module.app, ["daemon", "stop"])

    assert result.exit_code == 1
    assert "not running" in result.stdout


def test_daemon_stop_success_prints_the_message(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lifecycle, "stop_daemon", lambda: (True, "Daemon stopped (pid 42)."))

    result = runner.invoke(app_module.app, ["daemon", "stop"])

    assert result.exit_code == 0
    assert "Daemon stopped" in result.stdout


def test_daemon_status_prints_the_lifecycle_status(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lifecycle, "daemon_status", lambda: "Running (pid 42).")

    result = runner.invoke(app_module.app, ["daemon", "status"])

    assert result.exit_code == 0
    assert "Running" in result.stdout


def test_daemon_run_configures_logging_and_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    class FakeDaemon:
        """Records the foreground run."""

        def run(self) -> None:
            """Record execution."""
            calls.append("run")

    monkeypatch.setattr(daemon, "configure_logging", lambda: calls.append("logging"))
    monkeypatch.setattr(daemon, "build_daemon", lambda: FakeDaemon())

    result = runner.invoke(app_module.app, ["daemon", "run"])

    assert result.exit_code == 0
    assert calls == ["logging", "run"]


def test_require_docker_returns_the_available_adapter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Available:
        """Docker adapter stand-in that reports availability."""

        def is_available(self) -> bool:
            """Report the engine as reachable."""
            return True

    adapter = Available()
    monkeypatch.setattr(common, "DockerAdapter", lambda: adapter)

    assert common.require_docker() is adapter


def test_require_docker_exits_when_the_engine_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Unavailable:
        """Docker adapter stand-in that reports no engine."""

        def is_available(self) -> bool:
            """Report the engine as unreachable."""
            return False

    monkeypatch.setattr(common, "DockerAdapter", Unavailable)

    with pytest.raises(typer.Exit) as raised:
        common.require_docker()

    assert raised.value.exit_code == 1


def test_fail_prints_to_stderr_and_exits(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(typer.Exit) as raised:
        common.fail("broken", code=3)

    assert raised.value.exit_code == 3
    assert "Error: broken" in capsys.readouterr().err


def test_daemon_start_does_not_swallow_unexpected_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom() -> tuple[bool, str]:
        """Raise an unexpected lifecycle failure."""
        raise RuntimeError("unexpected")

    monkeypatch.setattr(lifecycle, "start_daemon", boom)

    result = runner.invoke(app_module.app, ["daemon", "start"])

    assert result.exit_code != 0
    assert isinstance(result.exception, RuntimeError)


def test_daemon_stop_does_not_swallow_unexpected_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom() -> tuple[bool, str]:
        """Raise an unexpected lifecycle failure."""
        raise RuntimeError("unexpected")

    monkeypatch.setattr(lifecycle, "stop_daemon", boom)

    result = runner.invoke(app_module.app, ["daemon", "stop"])

    assert result.exit_code != 0
    assert isinstance(result.exception, RuntimeError)


def test_common_require_docker_constructs_the_real_type(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    constructed: list[DockerAdapter] = []

    def factory() -> DockerAdapter:
        """Return a reachable adapter and retain it for the assertion."""
        adapter = DockerAdapter(client=object())
        constructed.append(adapter)
        return adapter

    monkeypatch.setattr(common, "DockerAdapter", factory)
    monkeypatch.setattr(DockerAdapter, "is_available", lambda self: True)

    result: Any = common.require_docker()

    assert result is constructed[0]
