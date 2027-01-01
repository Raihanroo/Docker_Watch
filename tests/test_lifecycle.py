"""Tests for the daemon process lifecycle.

The subprocess spawn and the kill path are replaced so no real process is
created or destroyed.
"""

from __future__ import annotations

import json
import signal
import subprocess
from pathlib import Path
from typing import Any

import pytest

from docker_watch.daemon import lifecycle


class FakePopen:
    """Stands in for subprocess.Popen."""

    def __init__(self, pid: int = 4242) -> None:
        self.pid = pid
        self.exit_code: int | None = None

    def poll(self) -> int | None:
        """Return the configured process exit code."""
        return self.exit_code

    def wait(self, timeout: float | None = None) -> int:
        """Return the configured process exit code."""
        del timeout
        return self.exit_code or 0


def test_start_creates_the_identity_pid_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lifecycle, "home_dir", lambda: tmp_path)
    monkeypatch.setattr(lifecycle, "read_pid", lambda: None)
    monkeypatch.setattr(lifecycle, "_wait_until_ready", lambda *args, **kwargs: (True, ""))

    captured: dict[str, Any] = {}

    def fake_popen(args: list[str], **kwargs: Any) -> FakePopen:
        """Record the spawn arguments."""
        captured["args"] = args
        captured["kwargs"] = kwargs
        return FakePopen()

    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    started, message = lifecycle.start_daemon()

    identity = json.loads((tmp_path / "dwatch.pid").read_text(encoding="utf-8"))
    assert started is True
    assert "4242" in message
    assert identity["pid"] == 4242
    assert identity["token"]
    assert captured["args"][1:5] == [
        "-m",
        lifecycle.WORKER_MODULE,
        "--instance-token",
        identity["token"],
    ]


def test_start_passes_the_log_file_to_the_worker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lifecycle, "home_dir", lambda: tmp_path)
    monkeypatch.setattr(lifecycle, "read_pid", lambda: None)
    monkeypatch.setattr(lifecycle, "_wait_until_ready", lambda *args, **kwargs: (True, ""))
    captured: dict[str, Any] = {}

    def fake_popen(args: list[str], **kwargs: Any) -> FakePopen:
        """Record the worker environment."""
        captured.update(kwargs)
        return FakePopen()

    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    lifecycle.start_daemon()

    environment = captured["env"]
    assert environment["DWATCH_LOG_FILE"] == str(tmp_path / "daemon.log")


def test_start_fails_when_the_worker_never_becomes_ready(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lifecycle, "home_dir", lambda: tmp_path)
    monkeypatch.setattr(lifecycle, "read_pid", lambda: None)
    monkeypatch.setattr(subprocess, "Popen", lambda args, **kwargs: FakePopen())
    monkeypatch.setattr(
        lifecycle, "_wait_until_ready", lambda *args, **kwargs: (False, "Docker unavailable")
    )
    terminated: list[int] = []
    monkeypatch.setattr(
        lifecycle, "_terminate", lambda pid, token="": terminated.append(pid) or True
    )

    started, message = lifecycle.start_daemon()

    assert started is False
    assert "Docker unavailable" in message
    assert terminated == [4242]
    assert not (tmp_path / "dwatch.pid").exists()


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
    (tmp_path / "dwatch.pid").write_text(
        json.dumps({"pid": 4242, "token": "instance"}), encoding="utf-8"
    )

    terminated: list[int] = []
    monkeypatch.setattr(
        lifecycle, "_terminate", lambda pid, token="": terminated.append(pid) or True
    )

    stopped, message = lifecycle.stop_daemon()

    assert stopped is True
    assert terminated == [4242]
    assert "4242" in message
    assert not (tmp_path / "dwatch.pid").exists()


def test_stop_reports_a_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lifecycle, "home_dir", lambda: tmp_path)
    monkeypatch.setattr(lifecycle, "read_pid", lambda: 4242)
    (tmp_path / "dwatch.pid").write_text(
        json.dumps({"pid": 4242, "token": "instance"}), encoding="utf-8"
    )
    monkeypatch.setattr(lifecycle, "_terminate", lambda pid, token="": False)

    stopped, message = lifecycle.stop_daemon()

    assert stopped is False
    assert "Could not stop" in message


def test_stop_refuses_when_the_identity_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lifecycle, "home_dir", lambda: tmp_path)
    monkeypatch.setattr(lifecycle, "read_pid", lambda: 4242)
    (tmp_path / "dwatch.pid").write_text(
        json.dumps({"pid": 5151, "token": "instance"}), encoding="utf-8"
    )

    stopped, message = lifecycle.stop_daemon()

    assert stopped is False
    assert "identity changed" in message


def test_a_running_daemon_identity_is_detected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lifecycle, "home_dir", lambda: tmp_path)
    monkeypatch.setattr(lifecycle, "_belongs_to_daemon", lambda pid, token: True)
    pid_file = tmp_path / "dwatch.pid"
    pid_file.write_text(json.dumps({"pid": 4242, "token": "token"}), encoding="utf-8")

    assert lifecycle.read_pid() == 4242


def test_a_reused_pid_from_another_process_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lifecycle, "home_dir", lambda: tmp_path)
    monkeypatch.setattr(lifecycle, "_is_running", lambda pid: True)
    monkeypatch.setattr(lifecycle, "_process_command", lambda pid: "python unrelated.py")
    pid_file = tmp_path / "dwatch.pid"
    pid_file.write_text(json.dumps({"pid": 4242, "token": "token"}), encoding="utf-8")

    assert lifecycle.read_pid() is None
    assert not pid_file.exists()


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
        assert probes == [(4242, 0)]


def test_the_pid_probe_reports_a_missing_process_as_not_running(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A PID that does not exist must not be reported as running."""

    def fake_kill(pid: int, sig: int) -> None:
        """Pretend the process does not exist."""
        del sig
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
    monkeypatch.setattr(lifecycle, "_wait_until_ready", lambda *args, **kwargs: (True, ""))
    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    lifecycle.start_daemon()

    if __import__("os").name == "nt":
        assert "creationflags" in captured
        assert "start_new_session" not in captured
    else:
        assert captured.get("start_new_session") is True


def test_a_large_log_is_rotated(tmp_path: Path) -> None:
    log_path = tmp_path / "daemon.log"
    log_path.write_text("x" * lifecycle.LOG_MAX_BYTES, encoding="utf-8")

    lifecycle._rotate_log(log_path)

    assert not log_path.exists()
    assert (tmp_path / "daemon.log.1").exists()


def test_termination_is_verified(monkeypatch: pytest.MonkeyPatch) -> None:
    signals: list[tuple[int, int]] = []
    running = iter([True, True, False])
    monkeypatch.setattr(lifecycle.os, "name", "posix")
    monkeypatch.setattr(lifecycle, "_is_running", lambda pid: next(running, False))
    monkeypatch.setattr(lifecycle.os, "kill", lambda pid, sig: signals.append((pid, sig)))

    assert lifecycle._terminate(4242) is True
    assert signals == [(4242, signal.SIGTERM)]


def test_forced_termination_failure_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lifecycle.os, "name", "posix")
    monkeypatch.setattr(lifecycle, "_is_running", lambda pid: True)

    def refuse(pid: int, sig: int) -> None:
        del pid, sig
        raise PermissionError("denied")

    monkeypatch.setattr(lifecycle.os, "kill", refuse)

    assert lifecycle._terminate(4242) is False
