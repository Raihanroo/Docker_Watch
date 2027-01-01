"""Docker engine adapter.

Wraps the Docker SDK behind :class:`~docker_watch.ports.protocols.DockerPort`.
Every SDK call is confined to this module so that the rest of the code never
imports the SDK directly.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any

from docker import from_env
from docker.errors import DockerException

from docker_watch.domain.models import (
    ContainerEvent,
    ContainerStat,
    ContainerState,
    EventKind,
    HealthStatus,
)
from docker_watch.domain.stats import calculate_cpu_percent, calculate_memory, calculate_network
from docker_watch.ports.protocols import EventPayload

if TYPE_CHECKING:
    from docker import DockerClient

logger = logging.getLogger(__name__)

#: Upper bound for concurrent Docker stats requests during one snapshot.
STATS_MAX_WORKERS = 8

#: Smallest container count for which a worker pool is worthwhile.
STATS_PARALLEL_MINIMUM = 2

_STATE_MAP: dict[str, ContainerState] = {
    "running": ContainerState.RUNNING,
    "exited": ContainerState.EXITED,
    "paused": ContainerState.PAUSED,
    "restarting": ContainerState.RESTARTING,
    "created": ContainerState.CREATED,
    "dead": ContainerState.DEAD,
    "removing": ContainerState.REMOVED,
    "removed": ContainerState.REMOVED,
}


class DockerUnavailableError(RuntimeError):
    """Raised when the Docker engine cannot be reached."""


class DockerAdapter:
    """Reads container state from the Docker engine."""

    def __init__(self, client: DockerClient | None = None) -> None:
        """Create the adapter, connecting lazily unless a client is supplied."""
        self._client = client
        self._connected = client is not None

    def _get_client(self) -> DockerClient:
        """Return a connected Docker client, raising a friendly error."""
        if self._client is not None:
            return self._client

        try:
            client = from_env()
            client.ping()
        except DockerException as exc:
            raise DockerUnavailableError(
                "Cannot reach the Docker daemon. Check that Docker is running and that "
                "you have permission to access the Docker socket. On Linux, add your user "
                "to the docker group: sudo usermod -aG docker $USER (then log out and in)."
            ) from exc

        self._client = client
        self._connected = True
        return client

    def is_available(self) -> bool:
        """Return True when the engine responds to a ping."""
        try:
            self._get_client().ping()
        except DockerUnavailableError:
            return False
        except Exception:
            logger.debug("Docker ping failed", exc_info=True)
            return False
        return True

    def list_stats(self) -> list[ContainerStat]:
        """Return a resource snapshot for every running container."""
        client = self._get_client()
        containers = client.containers.list()
        if len(containers) < STATS_PARALLEL_MINIMUM:
            return [stat for stat in map(self._stat_for, containers) if stat is not None]

        workers = min(STATS_MAX_WORKERS, len(containers))
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="dwatch-stats") as pool:
            stats = pool.map(self._stat_for, containers)
            return [stat for stat in stats if stat is not None]

    def _stat_for(self, container: Any) -> ContainerStat | None:
        """Build a stat for one container, or None when it disappeared."""
        try:
            raw = container.stats(stream=False)
            container.reload()
            attrs = container.attrs or {}
            state = attrs.get("State") or {}

            memory_mb, memory_percent = calculate_memory(raw)
            received, transmitted = calculate_network(raw)

            return ContainerStat(
                name=container.name,
                id=container.short_id,
                state=_map_state(container.status),
                health=_map_health(state),
                cpu_percent=calculate_cpu_percent(raw),
                memory_mb=memory_mb,
                memory_percent=memory_percent,
                network_rx_bytes=received,
                network_tx_bytes=transmitted,
            )
        except Exception:
            logger.debug("Skipping container during stats collection", exc_info=True)
            return None

    def read_logs(self, container: str, tail: int) -> list[str]:
        """Return the last ``tail`` log lines of a container."""
        client = self._get_client()
        raw = client.containers.get(container).logs(tail=tail, timestamps=True)
        return _decode(raw).splitlines()

    def stream_logs(self, container: str) -> Iterator[str]:
        """Yield log lines as the container produces them."""
        client = self._get_client()
        stream = client.containers.get(container).logs(
            stream=True, follow=True, tail=0, timestamps=True
        )
        for chunk in stream:
            line = _decode(chunk).rstrip()
            if line:
                yield line

    def stream_events(self) -> Iterator[EventPayload]:
        """Yield raw Docker events as they occur."""
        client = self._get_client()
        filters = {
            "type": "container",
            "event": ["die", "stop", "destroy", "start", "oom", "health_status"],
        }
        for event in client.events(decode=True, filters=filters):
            if isinstance(event, dict):
                yield event

    def list_problem_events(self) -> list[ContainerEvent]:
        """Return non-zero exits and unhealthy containers already on the engine."""
        problems: list[ContainerEvent] = []
        for container in self._get_client().containers.list(all=True):
            try:
                container.reload()
                state = (container.attrs or {}).get("State") or {}
                status = str(state.get("Status") or container.status or "").lower()
                exit_code = state.get("ExitCode")
                health = _map_health(state)
            except Exception:
                logger.debug("Skipping container during startup reconciliation", exc_info=True)
                continue

            if status == ContainerState.EXITED.value and isinstance(exit_code, int) and exit_code:
                problems.append(
                    ContainerEvent(
                        container=container.name,
                        kind=EventKind.CRASH,
                        detail=f"Container exited with code {exit_code}",
                        exit_code=exit_code,
                    )
                )
            elif status == ContainerState.RUNNING.value and health is HealthStatus.UNHEALTHY:
                problems.append(
                    ContainerEvent(
                        container=container.name,
                        kind=EventKind.UNHEALTHY,
                        detail="Healthcheck reported the container as unhealthy",
                    )
                )
        return problems

    def restart(self, container: str) -> None:
        """Restart a container by name."""
        client = self._get_client()
        client.containers.get(container).restart()

    def list_containers(self) -> list[Any]:
        """Return the raw container objects, used by the auditor."""
        return list(self._get_client().containers.list())

    def list_dangling_images(self) -> list[Any]:
        """Return images without a tag."""
        return list(self._get_client().images.list(filters={"dangling": True}))

    def list_dangling_volumes(self) -> list[Any]:
        """Return volumes not attached to any container."""
        return list(self._get_client().volumes.list(filters={"dangling": True}))


def _decode(payload: Any) -> str:
    """Decode a Docker byte payload into text."""
    if isinstance(payload, bytes):
        return payload.decode("utf-8", errors="replace")
    return str(payload)


def _map_state(status: str) -> ContainerState:
    """Map a Docker status string onto the domain state enum."""
    return _STATE_MAP.get(str(status).lower(), ContainerState.UNKNOWN)


def _map_health(state: dict[str, Any]) -> HealthStatus:
    """Map the engine health block onto the domain health enum."""
    health = state.get("Health") or {}
    raw = str(health.get("Status") or "").lower()
    if raw == "healthy":
        return HealthStatus.HEALTHY
    if raw == "unhealthy":
        return HealthStatus.UNHEALTHY
    if raw == "starting":
        return HealthStatus.STARTING
    return HealthStatus.NONE
