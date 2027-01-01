"""Runtime file protection helpers.

Docker Watch stores history, alert payloads and process identity below the
user's home directory. These helpers keep those files private on POSIX systems
and remain harmless no-ops on platforms without POSIX permissions.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

PRIVATE_DIRECTORY_MODE = 0o700
PRIVATE_FILE_MODE = 0o600


def ensure_private_directory(path: Path) -> Path:
    """Create a directory and restrict it to the current user."""
    path.mkdir(parents=True, exist_ok=True)
    _restrict(path, PRIVATE_DIRECTORY_MODE)
    return path


def ensure_private_file(path: Path) -> Path:
    """Create an empty private file without replacing existing content."""
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, PRIVATE_FILE_MODE)
    os.close(descriptor)
    restrict_file(path)
    return path


def restrict_file(path: Path) -> None:
    """Best-effort restriction of a runtime file to the current user."""
    _restrict(path, PRIVATE_FILE_MODE)


def _restrict(path: Path, mode: int) -> None:
    """Apply a POSIX mode when the platform and filesystem support it."""
    if os.name != "posix":
        return
    try:
        path.chmod(mode)
    except OSError:
        logger.debug("Could not tighten permissions on %s", path, exc_info=True)
