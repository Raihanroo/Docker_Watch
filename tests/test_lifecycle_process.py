"""Real subprocess tests for daemon start, readiness, identity and stop."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from docker_watch.daemon import lifecycle


@pytest.fixture
def daemon_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Route daemon state into an isolated temporary directory."""
    monkeypatch.setattr(lifecycle, "home_dir", lambda: tmp_path)
    monkeypatch.setattr(lifecycle, "WORKER_MODULE", "tests.daemon_worker_stub")
    return tmp_path


def test_a_real_worker_becomes_ready_and_is_stopped(daemon_home: Path) -> None:
    started, message = lifecycle.start_daemon()

    assert started is True, message
    identity = json.loads((daemon_home / "dwatch.pid").read_text(encoding="utf-8"))
    assert identity["pid"] > 0
    assert lifecycle.daemon_status() == f"Running (pid {identity['pid']})."

    stopped, stop_message = lifecycle.stop_daemon()

    assert stopped is True, stop_message
    assert not (daemon_home / "dwatch.pid").exists()
    assert lifecycle.daemon_status() == "Not running."


def test_a_second_start_is_refused_while_the_worker_runs(daemon_home: Path) -> None:
    started, _ = lifecycle.start_daemon()
    assert started is True

    second_started, message = lifecycle.start_daemon()

    assert second_started is False
    assert "already running" in message
    lifecycle.stop_daemon()


def test_a_concurrent_start_lock_is_refused(daemon_home: Path) -> None:
    lock = daemon_home / lifecycle.START_LOCK_NAME
    daemon_home.mkdir(parents=True, exist_ok=True)
    lock.write_text(str(os.getpid()), encoding="utf-8")

    started, message = lifecycle.start_daemon()

    assert started is False
    assert "already in progress" in message
    assert lock.exists()


def test_a_stale_start_lock_is_reclaimed(
    daemon_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock = daemon_home / lifecycle.START_LOCK_NAME
    daemon_home.mkdir(parents=True, exist_ok=True)
    lock.write_text("old", encoding="utf-8")
    stale = lifecycle.START_LOCK_STALE_SECONDS + 10
    monkeypatch.setattr(lifecycle.time, "time", lambda: lock.stat().st_mtime + stale)

    started, message = lifecycle.start_daemon()

    assert started is True, message
    assert not lock.exists()
    lifecycle.stop_daemon()


def test_a_child_that_exits_before_readiness_is_reported(
    daemon_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lifecycle, "WORKER_MODULE", "tests.daemon_worker_exits")

    started, message = lifecycle.start_daemon()

    assert started is False
    assert "worker exited during startup" in message
    assert not (daemon_home / "dwatch.pid").exists()


def test_pid_reuse_cannot_stop_an_unrelated_process(
    daemon_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pid_file = daemon_home / "dwatch.pid"
    pid_file.write_text(json.dumps({"pid": 4242, "token": "instance"}), encoding="utf-8")
    monkeypatch.setattr(lifecycle, "_is_running", lambda pid: True)
    monkeypatch.setattr(lifecycle, "_process_command", lambda pid: "python unrelated.py")

    assert lifecycle.read_pid() is None
    assert not pid_file.exists()


def test_ps_reports_an_unreaped_process_as_a_zombie(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_run(arguments: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        """Return the zombie state reported by macOS ps."""
        del kwargs
        return subprocess.CompletedProcess(arguments, 0, "Z+\n", "")

    monkeypatch.setattr(subprocess, "run", fake_run)

    assert lifecycle._is_zombie_from_ps(4242) is True


def test_windows_termination_waits_for_the_process_to_exit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    commands: list[list[str]] = []
    running = iter([True, True, False])
    monkeypatch.setattr(lifecycle.os, "name", "nt")
    monkeypatch.setattr(lifecycle, "_is_running", lambda pid: next(running, False))

    def fake_run(arguments: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        """Record taskkill and report success."""
        del kwargs
        commands.append(arguments)
        return subprocess.CompletedProcess(arguments, 0, b"", b"")

    monkeypatch.setattr(subprocess, "run", fake_run)

    assert lifecycle._terminate_windows(4242) is True
    assert commands == [[str(lifecycle.TASKKILL_PATH), "/PID", "4242", "/T"]]


def test_windows_termination_forces_a_stubborn_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    commands: list[list[str]] = []
    exited = iter([False, True])
    monkeypatch.setattr(lifecycle, "_wait_for_exit", lambda pid, timeout: next(exited))

    def fake_run(arguments: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        """Record both graceful and forced taskkill calls."""
        del kwargs
        commands.append(arguments)
        return subprocess.CompletedProcess(arguments, 0, b"", b"")

    monkeypatch.setattr(subprocess, "run", fake_run)

    assert lifecycle._terminate_windows(4242) is True
    assert [command[-1] for command in commands] == ["/T", "/F"]


def test_windows_termination_failure_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lifecycle, "_is_running", lambda pid: True)

    def fail_run(arguments: list[str], **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        """Simulate taskkill being unavailable."""
        del kwargs
        raise OSError(arguments)

    monkeypatch.setattr(subprocess, "run", fail_run)

    assert lifecycle._terminate_windows(4242) is False


@pytest.mark.skipif(os.name != "posix", reason="POSIX permission contract")
def test_runtime_files_are_private(daemon_home: Path) -> None:
    started, _ = lifecycle.start_daemon()
    assert started is True

    assert daemon_home.stat().st_mode & 0o777 == 0o700
    assert (daemon_home / "dwatch.pid").stat().st_mode & 0o777 == 0o600
    assert (daemon_home / "daemon.log").stat().st_mode & 0o777 == 0o600

    lifecycle.stop_daemon()
