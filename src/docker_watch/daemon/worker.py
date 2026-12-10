"""Daemon worker.

Runs two loops in parallel: one consuming the Docker event stream, one
polling resource thresholds. Both feed the same alerting path.
"""

from __future__ import annotations

import logging
import signal
import threading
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
from docker_watch.domain.models import EventKind
from docker_watch.ports.protocols import DockerPort, EventStorePort

logger = logging.getLogger(__name__)


class Daemon:
    """Coordinates the event stream and the threshold polling loop."""

    def __init__(
        self,
        config: Config,
        docker: DockerPort,
        store: EventStorePort,
        alerts: AlertService,
        healer: Healer,
    ) -> None:
        """Create the daemon with its collaborators."""
        self._config = config
        self._docker = docker
        self._store = store
        self._alerts = alerts
        self._healer = healer
        self._stop = threading.Event()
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

        event_thread = threading.Thread(target=self._event_loop, name="dwatch-events", daemon=True)
        event_thread.start()

        logger.info("dwatch daemon started")
        self._poll_loop()
        logger.info("dwatch daemon stopped")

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
        event = classify_event(raw_event)
        if event is None:
            return

        logger.info("Detected %s on %s: %s", event.kind.value, event.container, event.detail)
        self._alerts.handle(event.container, event.kind, event.detail)

        if event.kind in (EventKind.CRASH, EventKind.UNHEALTHY):
            self._healer.heal(event.container, event.kind)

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
            self._alerts.handle(breach.container, breach.kind, breach.detail)


def build_daemon(config: Config | None = None) -> Daemon:
    """Assemble a daemon from the configuration and the real adapters."""
    resolved = config or load_config()
    docker = DockerAdapter()
    store = SqliteEventStore(home_dir() / "history.db")
    alerts = AlertService(resolved, store, HttpNotifier(resolved), docker)
    healer = Healer(resolved, docker, store)
    return Daemon(resolved, docker, store, alerts, healer)
