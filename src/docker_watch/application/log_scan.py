"""Log inspection use-case."""

from __future__ import annotations

from collections.abc import Iterator

from docker_watch.domain.logs import filter_error_lines, is_error_line
from docker_watch.ports.protocols import DockerPort


class LogScanner:
    """Reads container logs and extracts the error lines."""

    def __init__(self, docker: DockerPort) -> None:
        """Create the scanner for a Docker port."""
        self._docker = docker

    def error_lines(self, container: str, tail: int = 500) -> list[str]:
        """Return the error lines from the tail of a container's log."""
        return filter_error_lines(self._docker.read_logs(container, tail=tail))

    def follow_errors(self, container: str) -> Iterator[str]:
        """Yield error lines as they are produced by a container."""
        for line in self._docker.stream_logs(container):
            if is_error_line(line):
                yield line
