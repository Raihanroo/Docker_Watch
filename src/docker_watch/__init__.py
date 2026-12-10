"""Docker Watch - monitor, alert and auto-heal Docker containers.

The package is organised in strict layers. Each layer may only depend on the
layers below it:

    domain       pure models and calculations, no I/O, no third-party imports
    ports        protocols describing what the application needs
    adapters     concrete implementations of the ports (Docker, SQLite, HTTP)
    application  use-cases orchestrating ports
    config       configuration models and loading
    security     redaction and secret handling helpers
    cli / ui     user interface layer
    daemon       long-running background worker
"""

from __future__ import annotations

__all__ = ["__version__"]

__version__ = "0.1.0"
