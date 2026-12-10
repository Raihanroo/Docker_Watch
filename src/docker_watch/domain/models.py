"""Core domain models.

These dataclasses are the vocabulary shared by every layer. They carry no
behaviour beyond validation and simple derived values so that they remain
free of infrastructure concerns.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from docker_watch.domain.enums import StrEnum

#: Upper bound for percentage values, expressed as a whole number.
MAX_PERCENT = 100


class HealthStatus(StrEnum):
    """Docker container health as reported by the engine."""

    HEALTHY = "healthy"
    UNHEALTHY = "unhealthy"
    STARTING = "starting"
    NONE = "none"


class ContainerState(StrEnum):
    """Lifecycle state of a container."""

    RUNNING = "running"
    EXITED = "exited"
    PAUSED = "paused"
    RESTARTING = "restarting"
    CREATED = "created"
    DEAD = "dead"
    REMOVED = "removed"
    UNKNOWN = "unknown"


class EventKind(StrEnum):
    """Kinds of notable container events tracked by Docker Watch."""

    CRASH = "crash"
    OOM = "oom"
    UNHEALTHY = "unhealthy"
    HIGH_CPU = "high_cpu"
    HIGH_MEMORY = "high_memory"
    AUTO_RESTART = "auto_restart"
    HEAL_GIVEUP = "heal_giveup"


class Severity(StrEnum):
    """Severity levels used by the audit report."""

    CRIT = "crit"
    WARN = "warn"
    INFO = "info"


@dataclass(frozen=True, slots=True)
class ContainerStat:
    """A point-in-time resource snapshot for one container."""

    name: str
    id: str
    state: ContainerState
    health: HealthStatus
    cpu_percent: float
    memory_mb: float
    memory_percent: float
    network_rx_bytes: int
    network_tx_bytes: int

    def __post_init__(self) -> None:
        """Normalise and validate the numeric fields."""
        if self.cpu_percent < 0:
            raise ValueError("cpu_percent must not be negative")
        if self.memory_mb < 0:
            raise ValueError("memory_mb must not be negative")
        if not 0 <= self.memory_percent <= MAX_PERCENT:
            raise ValueError("memory_percent must be between 0 and 100")
        if self.network_rx_bytes < 0 or self.network_tx_bytes < 0:
            raise ValueError("network byte counters must not be negative")

    @property
    def is_healthy(self) -> bool:
        """Return True when the container reports a healthy healthcheck."""
        return self.health is HealthStatus.HEALTHY

    @property
    def is_unhealthy(self) -> bool:
        """Return True when the container reports an unhealthy healthcheck."""
        return self.health is HealthStatus.UNHEALTHY

    @property
    def total_network_bytes(self) -> int:
        """Return the combined received and transmitted byte count."""
        return self.network_rx_bytes + self.network_tx_bytes


@dataclass(frozen=True, slots=True)
class Threshold:
    """Resource limits above which a container is considered to be breaching."""

    cpu_percent: float = 80.0
    memory_percent: float = 90.0

    def __post_init__(self) -> None:
        """Validate that both limits sit inside a sane range."""
        if not 0 < self.cpu_percent <= MAX_PERCENT:
            raise ValueError("cpu_percent must be in (0, 100]")
        if not 0 < self.memory_percent <= MAX_PERCENT:
            raise ValueError("memory_percent must be in (0, 100]")


@dataclass(frozen=True, slots=True)
class ThresholdBreach:
    """A single threshold violation detected on a container."""

    container: str
    kind: EventKind
    observed: float
    limit: float
    detail: str

    @property
    def severity(self) -> Severity:
        """Return the severity associated with this kind of breach."""
        if self.kind in (EventKind.CRASH, EventKind.OOM):
            return Severity.CRIT
        if self.kind is EventKind.UNHEALTHY:
            return Severity.WARN
        return Severity.INFO


@dataclass(frozen=True, slots=True)
class AuditFinding:
    """A single observation from the system audit."""

    severity: Severity
    target: str
    message: str


@dataclass(frozen=True, slots=True)
class LogLine:
    """A single log line extracted from a container."""

    timestamp: str
    content: str

    @property
    def is_error(self) -> bool:
        """Return True when the line matches the error pattern."""
        from docker_watch.domain.logs import is_error_line  # noqa: PLC0415 - breaks a cycle

        return is_error_line(self.content)


@dataclass(frozen=True, slots=True)
class ContainerEvent:
    """A classified container lifecycle event."""

    container: str
    kind: EventKind
    detail: str
    exit_code: int | None = None
    attributes: dict[str, str] = field(default_factory=dict)
