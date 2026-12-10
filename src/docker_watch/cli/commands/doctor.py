"""``dwatch doctor`` - the system audit."""

from __future__ import annotations

from docker_watch.adapters.docker_adapter import DockerAdapter
from docker_watch.application.audit import (
    audit_containers,
    audit_dangling_images,
    audit_dangling_volumes,
)
from docker_watch.cli.common import require_docker
from docker_watch.ui.tables import render_audit


def doctor() -> None:
    """Audit the Docker host and the running containers for common problems."""
    adapter: DockerAdapter = require_docker()
    findings = [
        *audit_dangling_images(adapter.list_dangling_images()),
        *audit_dangling_volumes(adapter.list_dangling_volumes()),
        *audit_containers(adapter.list_containers()),
    ]
    render_audit(findings)
