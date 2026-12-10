"""Ports layer.

Protocols describing what the application needs from the outside world.
Concrete implementations live in :mod:`docker_watch.adapters`. Depending on
these abstractions instead of on the Docker SDK directly is what keeps the
application layer testable and the dependency graph acyclic.
"""

from __future__ import annotations
