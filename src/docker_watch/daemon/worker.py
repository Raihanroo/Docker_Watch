"""Daemon worker.

Runs two loops in parallel: one consuming the Docker event stream, one
polling resource thresholds. Both feed the same alerting path.
"""

from __future__ import annotations

import logging
import signal
import threading
import time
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
from docker_watch.domain.models import ContainerEvent, EventKind
from docker_watch.ports.protocols import DockerPort, EventStorePort

logger = logging.getLogger(__name__)

#: How long a crash waits for the "stop" event that marks it as deliberate.
STOP_GRACE_SECONDS = 2.0

#: Longest wait between attempts to reopen the event stream.
MAX_RECONNECT_SECONDS = 30.0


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
        self._lock = threading.Lock()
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
        self._poll_loop()
        for timer in list(self._pending.values()):
            timer.join()
        logger.info("dwatch daemon stopped")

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
            self._stopped_at[name] = time.monotonic()
            timer = self._pending.pop(name, None)
            if timer is not None:
                timer.cancel()
            return
        if action == "start":
            self._stopped_at.pop(name, None)
            return

        event = classify_event(raw_event)
        if event is None:
            return

        if event.kind is not EventKind.CRASH or not self._grace:
            self._handle(event)
            return

        stopped = self._stopped_at.get(name)
        if stopped is not None and time.monotonic() - stopped < self._grace:
            return

        timer = threading.Timer(self._grace, self._handle, args=(event,))
        self._pending[name] = timer
        timer.start()

    def _handle(self, event: ContainerEvent) -> None:
        """Alert on one event and heal the container when eligible."""
        with self._lock:
            logger.info("Detected %s on %s: %s", event.kind.value, event.container, event.detail)
            self._alerts.handle(event.container, event.kind, event.detail)

            if event.kind not in (EventKind.CRASH, EventKind.UNHEALTHY):
                return
            outcome = self._healer.heal(event.container, event.kind)
            if outcome.gave_up:
                self._alerts.handle(
                    event.container, EventKind.HEAL_GIVEUP, outcome.reason, record=False
                )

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
    return Daemon(resolved, docker, store, alerts, healer, stop_grace_seconds=STOP_GRACE_SECONDS)


def main() -> None:
    """Run the daemon from the command line.

    ``dwatch daemon start`` spawns this module with ``python -m``, so the
    logging setup has to happen here: the parent process redirects this
    process's stdout and stderr into the daemon log file.
    """
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # httpx logs every request URL at INFO, and the Telegram URL embeds the bot
    # token, so its request log must stay out of the daemon log file.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    build_daemon().run()


if __name__ == "__main__":
    main()
