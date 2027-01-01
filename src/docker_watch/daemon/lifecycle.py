"""Daemon process lifecycle.

Manages the background process through an identity-bearing PID file. The
implementation is cross-platform: POSIX uses process groups and signals,
while Windows uses a new process group and ``taskkill``.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from docker_watch.config.models import home_dir
from docker_watch.security.runtime import (
    ensure_private_directory,
    ensure_private_file,
    restrict_file,
)

logger = logging.getLogger(__name__)

#: Child processes spawned by this parent, retained so they can be reaped.
_children: dict[int, subprocess.Popen[bytes]] = {}

PID_FILE_NAME = "dwatch.pid"
LOG_FILE_NAME = "daemon.log"
READY_FILE_NAME = "dwatch.ready"
START_LOCK_NAME = "dwatch.start.lock"

#: Module executed as a subprocess by the daemon.
WORKER_MODULE = "docker_watch.daemon.worker"

#: Maximum size of one daemon log generation.
LOG_MAX_BYTES = 5 * 1024 * 1024

#: Number of retained rotated log generations.
LOG_BACKUP_COUNT = 2

#: Longest time the parent waits for the worker to report readiness.
STARTUP_TIMEOUT_SECONDS = 15.0

#: A start lock older than this is treated as abandoned.
START_LOCK_STALE_SECONDS = 60.0

#: Interval between readiness checks.
STARTUP_POLL_SECONDS = 0.1

#: Time allowed for graceful termination before a forced stop.
TERMINATION_TIMEOUT_SECONDS = 5.0

#: Absolute paths to Windows process utilities.
SYSTEM_ROOT = Path(os.environ.get("SYSTEMROOT", r"C:\Windows"))
TASKLIST_PATH = SYSTEM_ROOT / "System32" / "tasklist.exe"
TASKKILL_PATH = SYSTEM_ROOT / "System32" / "taskkill.exe"
POWERSHELL_PATH = SYSTEM_ROOT / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"


def pid_file_path() -> Path:
    """Return the path of the PID file."""
    return home_dir() / PID_FILE_NAME


def log_file_path() -> Path:
    """Return the path of the daemon log file."""
    return home_dir() / LOG_FILE_NAME


def ready_file_path() -> Path:
    """Return the path of the startup readiness marker."""
    return home_dir() / READY_FILE_NAME


def _is_running(pid: int) -> bool:
    """Return True when a process with the given PID exists."""
    if pid <= 0:
        return False

    if os.name == "nt":
        return _is_running_windows(pid)

    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return not _is_zombie(pid)


def _is_zombie(pid: int) -> bool:
    """Return True when the process has exited but has not been reaped."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    except OSError:
        return _is_zombie_from_ps(pid)
    try:
        return stat.rsplit(")", 1)[1].split()[0] == "Z"
    except (IndexError, ValueError):
        return False


def _is_zombie_from_ps(pid: int) -> bool:
    """Return True when ``ps`` reports an unreaped process state."""
    try:
        output = subprocess.run(  # noqa: S603 - fixed argv, no shell
            ["/bin/ps", "-p", str(pid), "-o", "stat="],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        logger.debug("Could not query the process state", exc_info=True)
        return False
    return output.stdout.strip().startswith("Z")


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


def _process_command(pid: int) -> str:
    """Return the command line of a process, or an empty string."""
    if os.name == "nt":
        return _windows_process_command(pid)

    proc_cmdline = Path(f"/proc/{pid}/cmdline")
    try:
        if proc_cmdline.exists():
            return proc_cmdline.read_bytes().replace(b"\0", b" ").decode(errors="replace")
    except OSError:
        logger.debug("Could not read /proc command line", exc_info=True)

    try:
        output = subprocess.run(  # noqa: S603 - fixed argv, no shell
            ["/bin/ps", "-p", str(pid), "-o", "command="],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        logger.debug("Could not query the process command", exc_info=True)
        return ""
    return output.stdout.strip()


def _windows_process_command(pid: int) -> str:
    """Return a Windows process command line through CIM."""
    script = (
        f"$p = Get-CimInstance Win32_Process -Filter 'ProcessId={pid}'; "
        "if ($p) { $p.CommandLine }"
    )
    try:
        output = subprocess.run(  # noqa: S603 - fixed argv, no shell
            [POWERSHELL_PATH, "-NoProfile", "-NonInteractive", "-Command", script],
            check=False,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        logger.debug("Could not query the Windows process command", exc_info=True)
        return ""
    return output.stdout.strip()


def _read_identity(path: Path) -> tuple[int, str] | None:
    """Read and validate the PID file identity."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        pid = int(payload["pid"])
        token = str(payload["token"])
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
        return None
    if pid <= 0 or not token:
        return None
    return pid, token


def _belongs_to_daemon(pid: int, token: str) -> bool:
    """Return True when the live process carries the recorded daemon token."""
    if not _is_running(pid):
        return False
    return f"--instance-token {token}" in _process_command(pid)


def read_pid() -> int | None:
    """Return the PID of the verified running daemon, or None."""
    path = pid_file_path()
    if not path.exists():
        return None

    identity = _read_identity(path)
    if identity is None or not _belongs_to_daemon(*identity):
        path.unlink(missing_ok=True)
        return None

    return identity[0]


def _rotate_log(path: Path) -> None:
    """Rotate the daemon log before a new process appends to it."""
    try:
        if not path.exists() or path.stat().st_size < LOG_MAX_BYTES:
            return
    except OSError:
        logger.debug("Could not inspect the daemon log", exc_info=True)
        return

    oldest = path.with_name(f"{path.name}.{LOG_BACKUP_COUNT}")
    oldest.unlink(missing_ok=True)
    for generation in range(LOG_BACKUP_COUNT - 1, 0, -1):
        source = path.with_name(f"{path.name}.{generation}")
        if source.exists():
            source.replace(path.with_name(f"{path.name}.{generation + 1}"))
    path.replace(path.with_name(f"{path.name}.1"))
    for generation in range(1, LOG_BACKUP_COUNT + 1):
        restrict_file(path.with_name(f"{path.name}.{generation}"))


def _acquire_start_lock(home: Path) -> Path | None:
    """Claim the exclusive start lock, returning None when another start holds it."""
    path = home / START_LOCK_NAME
    for _ in range(2):
        try:
            descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            try:
                age = time.time() - path.stat().st_mtime
            except OSError:
                age = 0.0
            if age < START_LOCK_STALE_SECONDS:
                return None
            path.unlink(missing_ok=True)
            continue
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(str(os.getpid()))
        restrict_file(path)
        return path
    return None


def _write_identity(path: Path, pid: int, token: str) -> None:
    """Write the PID file atomically so a reader never sees a partial value."""
    temporary = path.with_name(f"{path.name}.tmp")
    ensure_private_file(temporary)
    temporary.write_text(json.dumps({"pid": pid, "token": token}), encoding="utf-8")
    restrict_file(temporary)
    temporary.replace(path)
    restrict_file(path)


def _spawn_worker(token: str, ready_path: Path, log_path: Path) -> subprocess.Popen[bytes]:
    """Spawn the detached worker process."""
    arguments = [
        sys.executable,
        "-m",
        WORKER_MODULE,
        "--instance-token",
        token,
        "--ready-file",
        str(ready_path),
    ]
    environment = {**os.environ, "DWATCH_INSTANCE_TOKEN": token}
    environment["DWATCH_LOG_FILE"] = str(log_path)
    if os.name == "nt":
        process = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
            arguments,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
            env=environment,
        )
    else:
        process = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
            arguments,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
            env=environment,
        )
    _children[process.pid] = process
    return process


def _reap_child(pid: int) -> None:
    """Reap a child spawned by this process after it has terminated."""
    process = _children.pop(pid, None)
    if process is None:
        return
    try:
        process.wait(timeout=TERMINATION_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        logger.debug("Child process %s was not reaped", pid)


def _wait_until_ready(
    process: subprocess.Popen[bytes], ready_path: Path, timeout: float = STARTUP_TIMEOUT_SECONDS
) -> tuple[bool, str]:
    """Wait for the worker readiness marker or an early process exit."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if ready_path.exists():
            return True, ""
        exit_code = process.poll()
        if exit_code is not None:
            return False, f"worker exited during startup with code {exit_code}"
        time.sleep(STARTUP_POLL_SECONDS)
    return False, f"worker did not become ready within {timeout:.0f} seconds"


def _log_tail(path: Path, lines: int = 8) -> str:
    """Return the end of the daemon log for a startup failure message."""
    try:
        content = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return "\n".join(content[-lines:])


def start_daemon() -> tuple[bool, str]:
    """Start the background daemon after confirming that it is ready."""
    existing = read_pid()
    if existing is not None:
        return False, f"Daemon is already running (pid {existing})."

    home = home_dir()
    ensure_private_directory(home)
    lock_path = _acquire_start_lock(home)
    if lock_path is None:
        return False, "Another daemon start is already in progress."

    log_path = log_file_path()
    ready_path = ready_file_path()
    try:
        ready_path.unlink(missing_ok=True)
        _rotate_log(log_path)
        ensure_private_file(log_path)

        token = secrets.token_hex(16)
        try:
            process = _spawn_worker(token, ready_path, log_path)
        except OSError as exc:
            return False, f"Could not start the daemon: {exc}"

        ready, reason = _wait_until_ready(process, ready_path)
        restrict_file(ready_path)
        ready_path.unlink(missing_ok=True)
        if not ready:
            if process.poll() is None:
                _terminate(process.pid, token)
            _reap_child(process.pid)
            details = _log_tail(log_path)
            suffix = f"\n{details}" if details else ""
            return False, f"Could not start the daemon: {reason}.{suffix}"

        if process.poll() is not None:
            _reap_child(process.pid)
            return False, "Could not start the daemon: worker exited after reporting readiness."

        _write_identity(pid_file_path(), process.pid, token)
        return True, f"Daemon started (pid {process.pid}). Log: {log_path}"
    finally:
        lock_path.unlink(missing_ok=True)


def stop_daemon() -> tuple[bool, str]:
    """Stop the verified running daemon."""
    pid = read_pid()
    if pid is None:
        return False, "Daemon is not running."

    identity = _read_identity(pid_file_path())
    if identity is None or identity[0] != pid:
        return False, "Daemon identity changed; refusing to stop the process."
    instance = identity[1]
    if not _terminate(pid, instance):
        return False, f"Could not stop the daemon (pid {pid})."

    _reap_child(pid)
    pid_file_path().unlink(missing_ok=True)
    return True, f"Daemon stopped (pid {pid})."


def daemon_status() -> str:
    """Return a human readable status line."""
    pid = read_pid()
    if pid is None:
        return "Not running."
    return f"Running (pid {pid})."


def _wait_for_exit(pid: int, timeout: float) -> bool:
    """Wait until a process disappears or the timeout expires."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _is_running(pid):
            return True
        time.sleep(0.1)
    return not _is_running(pid)


def _terminate(pid: int, instance: str = "") -> bool:  # noqa: PLR0911 - platform branches
    """Stop a process and verify that it has actually exited."""
    if instance and not _belongs_to_daemon(pid, instance):
        return False

    if os.name == "nt":
        return _terminate_windows(pid)

    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    except OSError:
        return False

    if _wait_for_exit(pid, TERMINATION_TIMEOUT_SECONDS):
        return True

    if instance and not _belongs_to_daemon(pid, instance):
        return False

    kill = getattr(signal, "SIGKILL", None)
    if kill is None:
        return False
    try:
        os.kill(pid, kill)
    except ProcessLookupError:
        return True
    except OSError:
        logger.debug("Could not force-kill pid %s", pid, exc_info=True)
        return False
    return _wait_for_exit(pid, TERMINATION_TIMEOUT_SECONDS)


def _terminate_windows(pid: int) -> bool:
    """Terminate a Windows process and wait for its exit."""
    try:
        subprocess.run(  # noqa: S603 - fixed argv, no shell
            [str(TASKKILL_PATH), "/PID", str(pid), "/T"],
            check=False,
            capture_output=True,
            timeout=TERMINATION_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    if _wait_for_exit(pid, TERMINATION_TIMEOUT_SECONDS):
        return True

    try:
        subprocess.run(  # noqa: S603 - fixed argv, no shell
            [str(TASKKILL_PATH), "/PID", str(pid), "/T", "/F"],
            check=False,
            capture_output=True,
            timeout=TERMINATION_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return _wait_for_exit(pid, TERMINATION_TIMEOUT_SECONDS)


def process_identity(pid: int) -> dict[str, Any]:
    """Return the stored identity for a PID, for diagnostics."""
    identity = _read_identity(pid_file_path())
    if identity is None or identity[0] != pid:
        return {}
    return {"pid": identity[0], "token": identity[1]}
