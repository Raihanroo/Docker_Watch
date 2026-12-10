"""Tests for the audit rules."""

from __future__ import annotations

from typing import Any

from docker_watch.application.audit import (
    audit_containers,
    audit_dangling_images,
    audit_dangling_volumes,
)
from docker_watch.domain.models import Severity


class FakeImage:
    """Minimal stand-in for a Docker image object."""

    def __init__(self, size: int = 0, tags: list[str] | None = None) -> None:
        self.attrs = {"Size": size}
        self.tags = tags or []


class FakeContainer:
    """Minimal stand-in for a Docker container object."""

    def __init__(
        self,
        *,
        name: str = "web",
        user: str = "",
        healthcheck: bool = False,
        memory: int = 0,
        privileged: bool = False,
        tags: list[str] | None = None,
    ) -> None:
        self.name = name
        self.attrs = {
            "Config": {"User": user, "Healthcheck": {"test": ["CMD"]} if healthcheck else None},
            "HostConfig": {"Memory": memory, "Privileged": privileged},
        }
        self.image = FakeImage(tags=tags if tags is not None else ["app:1.0"])


def test_root_user_is_flagged() -> None:
    findings = audit_containers([FakeContainer(user="")])
    assert any(f.severity is Severity.WARN and "root" in f.message for f in findings)


def test_explicit_root_is_flagged() -> None:
    findings = audit_containers([FakeContainer(user="root")])
    assert any("root" in f.message for f in findings)


def test_non_root_user_is_not_flagged() -> None:
    findings = audit_containers([FakeContainer(user="app")])
    assert not any("root" in f.message for f in findings)


def test_missing_healthcheck_is_reported_as_info() -> None:
    findings = audit_containers([FakeContainer()])
    assert any(f.severity is Severity.INFO and "HEALTHCHECK" in f.message for f in findings)


def test_privileged_container_is_critical() -> None:
    findings = audit_containers([FakeContainer(privileged=True)])
    assert any(f.severity is Severity.CRIT for f in findings)


def test_missing_memory_limit_is_reported() -> None:
    findings = audit_containers([FakeContainer(memory=0)])
    assert any("memory limit" in f.message for f in findings)


def test_latest_tag_is_reported() -> None:
    findings = audit_containers([FakeContainer(tags=["app:latest"])])
    assert any("latest" in f.message for f in findings)


def test_pinned_tag_is_not_reported() -> None:
    findings = audit_containers([FakeContainer(tags=["app:1.2.3"])])
    assert not any("latest" in f.message for f in findings)


def test_dangling_images_are_summarised() -> None:
    findings = audit_dangling_images([FakeImage(size=1024 * 1024), FakeImage(size=1024 * 1024)])
    assert len(findings) == 1
    assert findings[0].severity is Severity.WARN
    assert "2 dangling image" in findings[0].message


def test_no_dangling_images_produces_no_finding() -> None:
    assert audit_dangling_images([]) == []


def test_dangling_volumes_are_summarised() -> None:
    findings = audit_dangling_volumes([object()])
    assert len(findings) == 1
    assert "unused volume" in findings[0].message


def test_audit_of_empty_container_list_is_empty() -> None:
    assert audit_containers([]) == []


def test_findings_target_the_container_name() -> None:
    container: Any = FakeContainer(name="api")
    findings = audit_containers([container])
    assert all(f.target == "api" for f in findings)
