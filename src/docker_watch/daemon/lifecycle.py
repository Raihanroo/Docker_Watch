"""Daemon process lifecycle.

Manages the background process through a PID file. The implementation is
cross-platform: POSIX uses process groups, Windows uses a new process group
and taskkill, so the same code runs on both.
"""

from __future__ import annotations

import logging
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from docker_watch.config.models import home_dir

logger = logging.getLogger(__name__)

PID_FILE_NAME = "dwatch.pid"
LOG_FILE_NAME = "daemon.log"

#: Module executed as a subprocess by the daemon.
WORKER_MODULE = "docker_watch.daemon.worker"

#: Absolute path to the Windows task list utility.
TASKLIST_PATH = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "tasklist.exe"


def pid_file_path() -> Path:
    """Return the path of the PID file."""
    return home_dir() / PID_FILE_NAME


def log_file_path() -> Path:
    """Return the path of the daemon log file."""
    return home_dir() / LOG_FILE_NAME


def _is_running(pid: int) -> bool:
    """Return True when a process with the given PID exists.

    On POSIX the check uses signal 0, which probes without delivering
    anything. Windows has no equivalent, and ``os.kill`` there would actually
    terminate the process, so the process list is queried instead.
    """
    if pid <= 0:
        return False

    if os.name == "nt":
        return _is_running_windows(pid)

    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        # The process exists but belongs to another user.
        return True
    except OSError:
        return False
    return True


def _is_running_windows(pid: int) -> bool:
    """Check for a running process on Windows without signalling it."""
    try:
        output = subprocess.run(  # noqa: S603 - fixed argv, no shell
            [TASKLIST_PATH, "/FI", f"PID eq {pid}", "/NH"],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        logger.debug("Could not query the process list", exc_info=True)
        return False

    return str(pid) in output.stdout


def read_pid() -> int | None:
    """Return the PID of a running daemon, or None."""
    path = pid_file_path()
    if not path.exists():
        return None

    try:
        pid = int(path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        path.unlink(missing_ok=True)
        return None

    if not _is_running(pid):
        path.unlink(missing_ok=True)
        return None

    return pid


def start_daemon() -> tuple[bool, str]:
    """Start the background daemon.

    Returns a tuple of ``(started, message)``.
    """
    existing = read_pid()
    if existing is not None:
        return False, f"Daemon is already running (pid {existing})."

    home = home_dir()
    home.mkdir(parents=True, exist_ok=True)

    log_path = log_file_path()
    log_handle = log_path.open("a", encoding="utf-8")

    try:
        if os.name == "nt":
            process = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
                [sys.executable, "-m", WORKER_MODULE],
                stdout=log_handle,
                stderr=log_handle,
                stdin=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
            )
        else:
            process = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
                [sys.executable, "-m", WORKER_MODULE],
                stdout=log_handle,
                stderr=log_handle,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
    except OSError as exc:
        log_handle.close()
        return False, f"Could not start the daemon: {exc}"
    finally:
        # The child inherited the descriptor, so this process must let go of it.
        log_handle.close()

    pid_file_path().write_text(str(process.pid), encoding="utf-8")
    return True, f"Daemon started (pid {process.pid}). Log: {log_path}"


def stop_daemon() -> tuple[bool, str]:
    """Stop the running daemon.

    Returns a tuple of ``(stopped, message)``.
    """
    pid = read_pid()
    if pid is None:
        return False, "Daemon is not running."

    if not _terminate(pid):
        pid_file_path().unlink(missing_ok=True)
        return False, f"Could not stop the daemon (pid {pid})."

    pid_file_path().unlink(missing_ok=True)
    return True, f"Daemon stopped (pid {pid})."


def daemon_status() -> str:
    """Return a human readable status line."""
    pid = read_pid()
    if pid is None:
        return "Not running."
    return f"Running (pid {pid})."


def _terminate(pid: int) -> bool:
    """Ask a process to stop, using the mechanism of the current platform."""
    if os.name == "nt":
        return _terminate_windows(pid)

    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    except OSError:
        return False

    # Give the process a moment to shut down cleanly.
    for _ in range(50):
        if not _is_running(pid):
            return True
        time.sleep(0.1)

    kill = getattr(signal, "SIGKILL", None)
    if kill is None:
        logger.debug("SIGKILL is unavailable on this platform; pid %s stays alive", pid)
        return False

    try:
        os.kill(pid, kill)
    except OSError:
        logger.debug("Could not force-kill pid %s", pid, exc_info=True)
    return True


def _terminate_windows(pid: int) -> bool:
    """Terminate a process on Windows."""
    try:
        subprocess.run(
            [
                sys.executable,
                "-c",
                "import os, signal; os.kill(int(os.environ['DWATCH_PID']), signal.SIGTERM)",
            ],
            check=False,
            capture_output=True,
            env={**os.environ, "DWATCH_PID": str(pid)},
        )
    except OSError:
        return False
    return True
