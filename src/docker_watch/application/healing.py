"""Auto-heal use-case.

Restarts containers that crashed or became unhealthy, with a hard cap on the
number of attempts so a permanently broken container is not restarted forever.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

from docker_watch.config.models import Config
from docker_watch.domain.models import EventKind
from docker_watch.ports.protocols import DockerPort, EventStorePort

logger = logging.getLogger(__name__)

#: Event kinds that are eligible for an automatic restart.
HEALABLE_KINDS = frozenset({EventKind.CRASH, EventKind.UNHEALTHY})


@dataclass(frozen=True, slots=True)
class HealOutcome:
    """Result of a heal attempt."""

    restarted: bool
    attempt: int
    reason: str
    gave_up: bool = False


class Healer:
    """Restarts unhealthy containers within a configured budget."""

    def __init__(
        self,
        config: Config,
        docker: DockerPort,
        store: EventStorePort,
        *,
        wait: Callable[[float], bool] | None = None,
    ) -> None:
        """Create the healer with its collaborators."""
        self._config = config
        self._docker = docker
        self._store = store
        self._wait = wait or _uninterruptible_wait

    def attempts(self, container: str) -> int:
        """Return the number of restarts already performed for a container."""
        return self._store.heal_attempts(container)

    def reset_if_stable(self, container: str) -> None:
        """Clear the budget once a container has stayed healthy long enough."""
        last = self._store.last_heal_attempt_at(container)
        if last is None:
            return
        if time.time() - last >= self._config.heal_reset_minutes * 60:
            self._store.reset_heal_attempts(container)

    def heal(self, container: str, kind: EventKind) -> HealOutcome:
        """Attempt to restart a container when it is eligible and allowed."""
        if not self._config.auto_heal:
            return HealOutcome(restarted=False, attempt=0, reason="auto-heal disabled")

        if kind not in HEALABLE_KINDS:
            return HealOutcome(restarted=False, attempt=0, reason="not healable")

        used = self.attempts(container)
        if used >= self._config.max_restarts:
            self._store.record_event(
                container, EventKind.HEAL_GIVEUP.value, f"gave up after {used} attempts"
            )
            return HealOutcome(
                restarted=False,
                attempt=used,
                reason=f"restart budget of {self._config.max_restarts} exhausted",
                gave_up=True,
            )

        if self._config.heal_delay_seconds and self._wait(self._config.heal_delay_seconds):
            return HealOutcome(restarted=False, attempt=used, reason="shutdown requested")

        try:
            self._docker.restart(container)
        except Exception as exc:
            logger.warning("Auto-heal failed for %s: %s", container, exc)
            return HealOutcome(restarted=False, attempt=used, reason=f"restart failed: {exc}")

        attempt = used + 1
        attempt = self._store.increment_heal_attempt(container, int(time.time()))
        self._store.record_event(container, EventKind.AUTO_RESTART.value, f"attempt {attempt}")
        return HealOutcome(restarted=True, attempt=attempt, reason="restarted")


def _uninterruptible_wait(seconds: float) -> bool:
    """Wait for the configured delay without a shutdown signal."""
    time.sleep(seconds)
    return False
