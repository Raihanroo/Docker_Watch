"""Tests for the CLI layer.

Typer's runner is used so the commands are exercised end to end, with the
Docker and filesystem boundaries replaced.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from docker_watch.cli import app as app_module
from docker_watch.cli.commands import doctor, history, init, logs, top

runner = CliRunner()


def test_version_command_reports_the_version() -> None:
    result = runner.invoke(app_module.app, ["version"])
    assert result.exit_code == 0
    assert "dwatch" in result.stdout


def test_help_is_available() -> None:
    result = runner.invoke(app_module.app, ["--help"])
    assert result.exit_code == 0
    assert "monitor" in result.stdout.lower()


def test_daemon_status_reports_not_running(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("docker_watch.daemon.lifecycle.home_dir", lambda: tmp_path)
    result = runner.invoke(app_module.app, ["daemon", "status"])
    assert result.exit_code == 0
    assert "Not running" in result.stdout


def test_init_creates_a_config_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "config.yaml"

    def fake_write(path: Path | None = None, force: bool = False) -> Path:
        """Write the config into the temporary directory."""
        del force
        destination = path or target
        destination.write_text("thresholds:\n  cpu_percent: 80\n", encoding="utf-8")
        return destination

    monkeypatch.setattr(init, "write_default_config", fake_write)

    result = runner.invoke(app_module.app, ["init"])

    assert result.exit_code == 0
    assert target.exists()
    assert "Created" in result.stdout


def test_init_command_uses_the_config_writer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    written: list[Path] = []

    def fake_write(path: Path | None = None, force: bool = False) -> Path:
        """Record the path the command tried to write."""
        del force
        target = path or (tmp_path / "config.yaml")
        written.append(target)
        return target

    monkeypatch.setattr(init, "write_default_config", fake_write)

    result = runner.invoke(app_module.app, ["init"])

    assert result.exit_code == 0
    assert written


def test_history_command_renders_events(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(history, "home_dir", lambda: tmp_path)
    result = runner.invoke(app_module.app, ["history", "--days", "1"])
    assert result.exit_code == 0


def test_doctor_command_runs_against_the_adapter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class FakeAdapter:
        """Adapter stand-in with no containers."""

        def list_dangling_images(self) -> list[object]:
            """Return no dangling images."""
            return []

        def list_dangling_volumes(self) -> list[object]:
            """Return no dangling volumes."""
            return []

        def list_containers(self) -> list[object]:
            """Return no containers."""
            return []

    monkeypatch.setattr(doctor, "require_docker", lambda: FakeAdapter())

    result = runner.invoke(app_module.app, ["doctor"])

    assert result.exit_code == 0


def test_logs_command_reports_missing_container(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.conftest import FakeDocker

    docker = FakeDocker(logs={"web": ["ERROR boom"]})
    monkeypatch.setattr(logs, "require_docker", lambda: docker)

    result = runner.invoke(app_module.app, ["logs", "web", "--errors"])

    assert result.exit_code == 0
    assert "ERROR boom" in result.stdout


def test_logs_command_reports_when_nothing_matches(monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.conftest import FakeDocker

    docker = FakeDocker(logs={"web": ["INFO fine"]})
    monkeypatch.setattr(logs, "require_docker", lambda: docker)

    result = runner.invoke(app_module.app, ["logs", "web", "--errors"])

    assert result.exit_code == 0
    assert "No matching log lines found." in result.stdout


def test_top_command_calls_the_dashboard(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[float, float]] = []

    def fake_run_top(interval: float, limit: float) -> None:
        """Record the arguments the dashboard was called with."""
        calls.append((interval, limit))

    monkeypatch.setattr(top, "require_docker", lambda: object())
    monkeypatch.setattr(top, "run_top", fake_run_top)

    result = runner.invoke(app_module.app, ["top", "--interval", "3", "--limit", "70"])

    assert result.exit_code == 0
    assert calls == [(3.0, 70.0)]
