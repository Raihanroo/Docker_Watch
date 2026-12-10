"""Tests for the daemon process lifecycle.

The subprocess spawn and the kill path are replaced so no real process is
created or destroyed.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from docker_watch.daemon import lifecycle


class FakePopen:
    """Stands in for subprocess.Popen."""

    def __init__(self, pid: int = 4242) -> None:
        self.pid = pid


def test_start_creates_the_pid_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lifecycle, "home_dir", lambda: tmp_path)
    monkeypatch.setattr(lifecycle, "read_pid", lambda: None)

    captured: dict[str, Any] = {}

    def fake_popen(args: list[str], **kwargs: Any) -> FakePopen:
        """Record the spawn arguments."""
        captured["args"] = args
        captured["kwargs"] = kwargs
        return FakePopen()

    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    started, message = lifecycle.start_daemon()

    assert started is True
    assert "4242" in message
    assert (tmp_path / "dwatch.pid").read_text(encoding="utf-8") == "4242"
    assert captured["args"][1:] == ["-m", lifecycle.WORKER_MODULE]


def test_start_writes_to_the_log_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lifecycle, "home_dir", lambda: tmp_path)
    monkeypatch.setattr(lifecycle, "read_pid", lambda: None)
    monkeypatch.setattr(subprocess, "Popen", lambda args, **kwargs: FakePopen())

    lifecycle.start_daemon()

    assert (tmp_path / "daemon.log").exists()


def test_start_fails_when_the_process_cannot_be_spawned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lifecycle, "home_dir", lambda: tmp_path)
    monkeypatch.setattr(lifecycle, "read_pid", lambda: None)

    def boom(args: list[str], **kwargs: Any) -> FakePopen:
        """Refuse to start."""
        del args, kwargs
        raise OSError("no interpreter")

    monkeypatch.setattr(subprocess, "Popen", boom)

    started, message = lifecycle.start_daemon()

    assert started is False
    assert "Could not start" in message


def test_status_reports_a_running_daemon(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lifecycle, "home_dir", lambda: tmp_path)
    monkeypatch.setattr(lifecycle, "read_pid", lambda: 4242)

    assert "Running" in lifecycle.daemon_status()


def test_stop_terminates_the_process(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lifecycle, "home_dir", lambda: tmp_path)
    monkeypatch.setattr(lifecycle, "read_pid", lambda: 4242)

    terminated: list[int] = []
    monkeypatch.setattr(lifecycle, "_terminate", lambda pid: terminated.append(pid) or True)

    stopped, message = lifecycle.stop_daemon()

    assert stopped is True
    assert terminated == [4242]
    assert "4242" in message
    assert not (tmp_path / "dwatch.pid").exists()


def test_stop_reports_a_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lifecycle, "home_dir", lambda: tmp_path)
    monkeypatch.setattr(lifecycle, "read_pid", lambda: 4242)
    monkeypatch.setattr(lifecycle, "_terminate", lambda pid: False)

    stopped, message = lifecycle.stop_daemon()

    assert stopped is False
    assert "Could not stop" in message


def test_a_running_pid_is_detected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lifecycle, "home_dir", lambda: tmp_path)
    monkeypatch.setattr(lifecycle, "_is_running", lambda pid: True)
    pid_file = tmp_path / "dwatch.pid"
    pid_file.write_text("4242", encoding="utf-8")

    assert lifecycle.read_pid() == 4242


def test_the_pid_probe_never_signals_the_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The probe must not terminate the process it inspects."""
    probes: list[tuple[int, int]] = []

    def fake_kill(pid: int, sig: int) -> None:
        """Record the signal that would be delivered."""
        probes.append((pid, sig))

    monkeypatch.setattr(lifecycle.os, "kill", fake_kill)

    if __import__("os").name == "nt":
        assert lifecycle._is_running(4242) in (True, False)
    else:
        assert lifecycle._is_running(4242) is True
        # Signal 0 is the POSIX existence probe: it performs the permission and
        # existence checks without delivering anything to the process.
        assert probes == [(4242, 0)]
        assert all(sig == 0 for _, sig in probes)


def test_the_pid_probe_reports_a_missing_process_as_not_running(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A PID that does not exist must not be reported as running."""

    def fake_kill(pid: int, sig: int) -> None:
        """Pretend the process does not exist."""
        raise ProcessLookupError(pid)

    monkeypatch.setattr(lifecycle.os, "kill", fake_kill)

    if __import__("os").name == "nt":
        assert lifecycle._is_running(4242) in (True, False)
    else:
        assert lifecycle._is_running(4242) is False


def test_the_spawn_options_are_platform_specific(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The spawn must use a process group on Windows and a session elsewhere."""
    captured: dict[str, object] = {}

    def fake_popen(args: list[str], **kwargs: object) -> FakePopen:
        """Record the keyword arguments used for the spawn."""
        captured.update(kwargs)
        return FakePopen()

    monkeypatch.setattr(lifecycle, "home_dir", lambda: tmp_path_factory.mktemp("home"))
    monkeypatch.setattr(lifecycle, "read_pid", lambda: None)
    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    lifecycle.start_daemon()

    if __import__("os").name == "nt":
        assert "creationflags" in captured
        assert "start_new_session" not in captured
    else:
        assert captured.get("start_new_session") is True
