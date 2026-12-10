"""Audit use-case.

Inspects the engine and the running containers for common misconfigurations.
The rules live in the domain so they can be unit tested without Docker.
"""

from __future__ import annotations

from typing import Any

from docker_watch.domain.models import AuditFinding, Severity


def audit_containers(containers: list[Any]) -> list[AuditFinding]:
    """Return findings for the given container objects."""
    findings: list[AuditFinding] = []

    for container in containers:
        attrs = getattr(container, "attrs", {}) or {}
        config = attrs.get("Config") or {}
        host_config = attrs.get("HostConfig") or {}
        name = getattr(container, "name", "unknown")

        if _runs_as_root(config):
            findings.append(
                AuditFinding(
                    severity=Severity.WARN,
                    target=name,
                    message="Container runs as the root user",
                )
            )

        if not config.get("Healthcheck"):
            findings.append(
                AuditFinding(
                    severity=Severity.INFO,
                    target=name,
                    message="No HEALTHCHECK is defined for this container",
                )
            )

        if not host_config.get("Memory"):
            findings.append(
                AuditFinding(
                    severity=Severity.INFO,
                    target=name,
                    message="No memory limit is set for this container",
                )
            )

        if host_config.get("Privileged"):
            findings.append(
                AuditFinding(
                    severity=Severity.CRIT,
                    target=name,
                    message="Container runs in privileged mode",
                )
            )

        tags = list(getattr(getattr(container, "image", None), "tags", []) or [])
        if not tags or any(tag.endswith(":latest") for tag in tags):
            findings.append(
                AuditFinding(
                    severity=Severity.INFO,
                    target=name,
                    message="Image is untagged or uses the mutable 'latest' tag",
                )
            )

    return findings


def audit_dangling_images(images: list[Any]) -> list[AuditFinding]:
    """Return findings for images without a tag."""
    if not images:
        return []

    size_mb = (
        sum((getattr(image, "attrs", {}) or {}).get("Size", 0) or 0 for image in images)
        / 1024
        / 1024
    )

    return [
        AuditFinding(
            severity=Severity.WARN,
            target="global",
            message=(
                f"{len(images)} dangling image(s) using {size_mb:.0f} MB. "
                "Reclaim with: docker image prune"
            ),
        )
    ]


def audit_dangling_volumes(volumes: list[Any]) -> list[AuditFinding]:
    """Return findings for volumes not attached to any container."""
    if not volumes:
        return []

    return [
        AuditFinding(
            severity=Severity.WARN,
            target="global",
            message=(f"{len(volumes)} unused volume(s). Reclaim with: docker volume prune"),
        )
    ]


def _runs_as_root(config: dict[str, Any]) -> bool:
    """Return True when the container's user is unset or explicitly root."""
    user = str(config.get("User") or "").strip().lower()
    return user in ("", "root", "0", "0:0")
