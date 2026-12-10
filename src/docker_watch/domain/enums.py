"""String enumerations compatible with Python 3.10 and newer.

:class:`enum.StrEnum` only exists from Python 3.11 onwards, so this module
provides an equivalent base class that behaves the same way: members compare
equal to their string value and render as that value.
"""

from __future__ import annotations

import sys
from enum import Enum

if sys.version_info >= (3, 11):
    from enum import StrEnum
else:  # pragma: no cover - exercised on Python 3.10 only

    class StrEnum(str, Enum):
        """A string enum for Python versions without :class:`enum.StrEnum`."""

        def __str__(self) -> str:
            """Return the member value."""
            return str(self.value)

        def __format__(self, format_spec: str) -> str:
            """Format the member using its string value."""
            return str.__format__(str(self.value), format_spec)


__all__ = ["StrEnum"]
