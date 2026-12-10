"""Domain layer.

Everything in this package is pure: no network, no filesystem, no Docker
imports. This is what makes the business rules trivially testable and keeps
the dependency graph pointing in one direction only.
"""

from __future__ import annotations
