"""Tests for private runtime files and typed-package packaging."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from docker_watch.adapters.sqlite_store import SqliteEventStore
from docker_watch.config.models import write_default_config
from docker_watch.security.runtime import (
    PRIVATE_DIRECTORY_MODE,
    PRIVATE_FILE_MODE,
    ensure_private_directory,
    ensure_private_file,
    restrict_file,
)


@pytest.mark.skipif(os.name != "posix", reason="POSIX permission contract")
def test_a_private_directory_is_created_with_owner_only_access(tmp_path: Path) -> None:
    path = ensure_private_directory(tmp_path / "state")

    assert path.stat().st_mode & 0o777 == PRIVATE_DIRECTORY_MODE


@pytest.mark.skipif(os.name != "posix", reason="POSIX permission contract")
def test_a_private_file_is_created_without_replacing_content(tmp_path: Path) -> None:
    path = tmp_path / "state" / "runtime"
    ensure_private_file(path)
    path.write_text("kept", encoding="utf-8")

    ensure_private_file(path)

    assert path.read_text(encoding="utf-8") == "kept"
    assert path.stat().st_mode & 0o777 == PRIVATE_FILE_MODE


@pytest.mark.skipif(os.name != "posix", reason="POSIX permission contract")
def test_an_existing_public_file_is_restricted(tmp_path: Path) -> None:
    path = tmp_path / "runtime"
    path.write_text("value", encoding="utf-8")
    path.chmod(0o644)

    restrict_file(path)

    assert path.stat().st_mode & 0o777 == PRIVATE_FILE_MODE


@pytest.mark.skipif(os.name != "posix", reason="POSIX permission contract")
def test_the_history_database_and_directory_are_private(tmp_path: Path) -> None:
    database = tmp_path / "state" / "history.db"
    store = SqliteEventStore(database)
    store.record_event("web", "crash", "exit 7")

    assert database.stat().st_mode & 0o777 == PRIVATE_FILE_MODE
    assert database.parent.stat().st_mode & 0o777 == PRIVATE_DIRECTORY_MODE


@pytest.mark.skipif(os.name != "posix", reason="POSIX permission contract")
def test_the_generated_config_is_private(tmp_path: Path) -> None:
    path = write_default_config(tmp_path / "state" / "config.yaml")

    assert path.stat().st_mode & 0o777 == PRIVATE_FILE_MODE
    assert path.parent.stat().st_mode & 0o777 == PRIVATE_DIRECTORY_MODE


def test_the_typed_package_marker_exists() -> None:
    marker = Path(__file__).parents[1] / "src" / "docker_watch" / "py.typed"

    assert marker.is_file()
