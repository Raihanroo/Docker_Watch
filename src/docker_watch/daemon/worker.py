"""Daemon worker.

Runs two loops in parallel: one consuming the Docker event stream, one
polling resource thresholds. Both feed the same alerting path.
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from types import FrameType
from typing import Any

from docker_watch.adapters.docker_adapter import DockerAdapter
from docker_watch.adapters.http_notifier import HttpNotifier
from docker_watch.adapters.sqlite_store import SqliteEventStore
from docker_watch.application.alerting import AlertService
from docker_watch.application.healing import Healer
from docker_watch.application.monitoring import Monitor
from docker_watch.config.models import Config, home_dir, load_config
from docker_watch.domain.events import classify_event
from docker_watch.domain.models import ContainerEvent, ContainerState, EventKind
from docker_watch.ports.protocols import DockerPort, EventStorePort
from docker_watch.security.runtime import ensure_private_directory, restrict_file

logger = logging.getLogger(__name__)

#: How long a crash waits for the "stop" event that marks it as deliberate.
STOP_GRACE_SECONDS = 2.0

#: Longest wait between attempts to reopen the event stream.
MAX_RECONNECT_SECONDS = 30.0

#: Maximum size of one daemon log generation.
LOG_MAX_BYTES = 5 * 1024 * 1024

#: Number of retained rotated log generations.
LOG_BACKUP_COUNT = 2


class Daemon:
    """Coordinates the event stream and the threshold polling loop."""

    def __init__(
        self,
        config: Config,
        docker: DockerPort,
        store: EventStorePort,
        alerts: AlertService,
        healer: Healer,
        *,
        stop_grace_seconds: float = 0.0,
    ) -> None:
        """Create the daemon with its collaborators."""
        self._config = config
        self._docker = docker
        self._store = store
        self._alerts = alerts
        self._healer = healer
        self._stop = threading.Event()
        self._grace = stop_grace_seconds
        self._container_locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()
        self._state_guard = threading.Lock()
        self._pending: dict[str, threading.Timer] = {}
        self._stopped_at: dict[str, float] = {}
        self._monitor = Monitor(docker, config.thresholds)

    def request_stop(self, signum: int | None = None, frame: FrameType | None = None) -> None:
        """Ask the daemon to shut down cleanly."""
        del frame
        if signum is not None:
            logger.info("Received signal %s, shutting down", signum)
        self._stop.set()

    def install_signal_handlers(self) -> None:
        """Register handlers so SIGINT and SIGTERM stop the daemon cleanly."""
        for signal_name in ("SIGTERM", "SIGINT"):
            handler = getattr(signal, signal_name, None)
            if handler is not None:
                signal.signal(handler, self.request_stop)

    def run(self) -> None:
        """Run both loops until a stop is requested."""
        self.install_signal_handlers()

        event_thread = threading.Thread(
            target=self._watch_events, name="dwatch-events", daemon=True
        )
        event_thread.start()

        logger.info("dwatch daemon started")
        try:
            self._poll_loop()
        finally:
            self._clear_pending()
            self._clear_state()
        logger.info("dwatch daemon stopped")

    def reconcile(self) -> None:
        """Handle crash and health problems that existed before startup."""
        try:
            problems = self._docker.list_problem_events()
        except Exception:
            logger.exception("Startup reconciliation failed")
            return
        for event in problems:
            self._safe_handle(event)

    def prepare(self) -> None:
        """Validate the runtime dependencies required to serve events."""
        if not self._docker.is_available():
            logger.error("Cannot reach the Docker daemon")
            raise SystemExit("Cannot reach the Docker daemon.")

    def _safe_handle(self, event: ContainerEvent) -> None:
        """Handle an event without allowing a transient failure to stop a loop."""
        try:
            self._handle(event)
        except Exception:
            logger.exception("Failed to handle %s for %s", event.kind.value, event.container)

    def _watch_events(self) -> None:
        """Keep the event stream open, reconnecting with a growing delay."""
        delay = 1.0
        while not self._stop.is_set():
            opened = time.monotonic()
            self._event_loop()
            if time.monotonic() - opened > MAX_RECONNECT_SECONDS:
                delay = 1.0
            if self._stop.wait(delay):
                return
            logger.warning("Reconnecting to the Docker event stream")
            delay = min(delay * 2, MAX_RECONNECT_SECONDS)

    def _event_loop(self) -> None:
        """Consume the Docker event stream until the daemon stops."""
        try:
            for raw_event in self._docker.stream_events():
                if self._stop.is_set():
                    return
                self._process_event(raw_event)
        except Exception:
            logger.exception("Event stream terminated unexpectedly")

    def _process_event(self, raw_event: dict[str, Any]) -> None:
        """Classify one raw event and act on it."""
        action = str(raw_event.get("Action") or raw_event.get("status") or "")
        name = str(raw_event.get("Actor", {}).get("Attributes", {}).get("name", ""))

        if action in ("stop", "destroy"):
            self._record_stop(name, remove_state=action == "destroy")
            return
        if action == "start":
            with self._state_guard:
                self._stopped_at.pop(name, None)
            return

        event = classify_event(raw_event)
        if event is None:
            return

        if event.kind is not EventKind.CRASH or not self._grace:
            self._safe_handle(event)
            return

        with self._state_guard:
            stopped = self._stopped_at.get(name)
        if stopped is not None and time.monotonic() - stopped < self._grace:
            return

        timer = threading.Timer(self._grace, self._run_pending, args=(name, event))
        with self._state_guard:
            previous = self._pending.get(name)
            self._pending[name] = timer
        if previous is not None:
            previous.cancel()
        timer.start()

    def _record_stop(self, name: str, *, remove_state: bool) -> None:
        """Record a deliberate stop and cancel any delayed crash handling."""
        with self._state_guard:
            self._stopped_at[name] = time.monotonic()
            timer = self._pending.pop(name, None)
        if timer is not None:
            timer.cancel()
        if remove_state:
            self._clear_container_state(name)

    def _run_pending(self, name: str, event: ContainerEvent) -> None:
        """Run one delayed event and remove its completed timer state."""
        with self._state_guard:
            self._pending.pop(name, None)
        if self._stop.is_set():
            return
        self._safe_handle(event)

    def _clear_pending(self) -> None:
        """Cancel every delayed event that has not run yet."""
        with self._state_guard:
            timers = list(self._pending.values())
            self._pending.clear()
        for timer in timers:
            timer.cancel()
        for timer in timers:
            timer.join()

    def _clear_container_state(self, name: str) -> None:
        """Forget retained state for a container that no longer exists."""
        with self._state_guard:
            self._stopped_at.pop(name, None)
        with self._locks_guard:
            lock = self._container_locks.get(name)
            if lock is not None and not lock.locked():
                self._container_locks.pop(name, None)

    def _clear_state(self) -> None:
        """Release all per-container state during shutdown."""
        with self._state_guard:
            names = set(self._stopped_at) | set(self._pending)
        for name in names:
            self._clear_container_state(name)
        with self._locks_guard:
            self._container_locks.clear()

    def _handle(self, event: ContainerEvent) -> None:
        """Alert on one event and heal the container when eligible."""
        with self._container_lock(event.container):
            logger.info("Detected %s on %s: %s", event.kind.value, event.container, event.detail)
            self._alerts.handle(
                event.container,
                event.kind,
                event.detail,
                suppress_repeat_record=event.kind in (EventKind.HIGH_CPU, EventKind.HIGH_MEMORY),
            )

            if event.kind not in (EventKind.CRASH, EventKind.UNHEALTHY):
                return
            self._healer.reset_if_stable(event.container)
            outcome = self._healer.heal(event.container, event.kind)
            if outcome.gave_up:
                self._alerts.handle(
                    event.container, EventKind.HEAL_GIVEUP, outcome.reason, record=False
                )

    def _container_lock(self, container: str) -> threading.Lock:
        """Return the lock that serialises work for one container."""
        with self._locks_guard:
            return self._container_locks.setdefault(container, threading.Lock())

    def _poll_loop(self) -> None:
        """Poll resource thresholds at the configured interval."""
        while not self._stop.is_set():
            self._poll_once()
            self._stop.wait(self._config.poll_seconds)

    def _poll_once(self) -> None:
        """Evaluate every container against the configured thresholds."""
        try:
            snapshot = self._monitor.snapshot()
        except Exception:
            logger.exception("Threshold poll failed")
            return

        for breach in snapshot.breaches:
            try:
                self._alerts.handle(
                    breach.container,
                    breach.kind,
                    breach.detail,
                    suppress_repeat_record=True,
                )
            except Exception:
                logger.exception("Failed to handle a threshold breach for %s", breach.container)

        for stat in snapshot.stats:
            if stat.state is ContainerState.RUNNING and not stat.is_unhealthy:
                try:
                    self._healer.reset_if_stable(stat.name)
                except Exception:
                    logger.exception("Failed to update the heal budget for %s", stat.name)

        try:
            self._alerts.retry_notifications()
        except Exception:
            logger.exception("Notification retry failed")


def build_daemon(config: Config | None = None) -> Daemon:
    """Assemble a daemon from the configuration and the real adapters."""
    resolved = config or load_config()
    docker = DockerAdapter()
    store = SqliteEventStore(
        home_dir() / "history.db",
        retention_days=resolved.history_retention_days,
        max_rows=resolved.history_max_rows,
    )
    alerts = AlertService(resolved, store, HttpNotifier(resolved), docker)
    stop_event = threading.Event()
    healer = Healer(resolved, docker, store, wait=stop_event.wait)
    daemon = Daemon(resolved, docker, store, alerts, healer, stop_grace_seconds=STOP_GRACE_SECONDS)
    daemon._stop = stop_event
    return daemon


def configure_logging() -> None:
    """Configure daemon logging and keep credential-bearing URLs out of it."""
    log_file = os.environ.get("DWATCH_LOG_FILE")
    if log_file:
        log_path = Path(log_file)
        ensure_private_directory(log_path.parent)
        handler: logging.Handler = RotatingFileHandler(
            log_path,
            maxBytes=LOG_MAX_BYTES,
            backupCount=LOG_BACKUP_COUNT,
            encoding="utf-8",
        )
        restrict_file(log_path)
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
            handlers=[handler],
        )
    else:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def main() -> None:
    """Run the daemon from the command line.

    ``dwatch daemon start`` spawns this module with ``python -m``, so the
    logging setup has to happen here: the parent process redirects this
    process's stdout and stderr into the daemon log file.
    """
    parser = argparse.ArgumentParser(description="Run the Docker Watch daemon")
    parser.add_argument("--instance-token", default="")
    parser.add_argument("--ready-file", default="")
    arguments, _ = parser.parse_known_args()

    configure_logging()
    try:
        daemon = build_daemon()
        daemon.prepare()
    except SystemExit:
        logger.exception("Daemon startup validation failed")
        raise
    except Exception:
        logger.exception("Daemon startup failed")
        raise

    if arguments.ready_file:
        Path(arguments.ready_file).write_text("ready", encoding="utf-8")
    daemon.reconcile()
    daemon.run()


if __name__ == "__main__":
    main()
