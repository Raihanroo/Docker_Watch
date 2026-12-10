"""Shared helpers for the command layer."""

from __future__ import annotations

from typing import NoReturn

import typer

from docker_watch.adapters.docker_adapter import DockerAdapter


def fail(message: str, code: int = 1) -> NoReturn:
    """Print an error message and exit with a non-zero status."""
    typer.secho(f"Error: {message}", fg=typer.colors.RED, err=True)
    raise typer.Exit(code=code)


def require_docker() -> DockerAdapter:
    """Return a Docker adapter, exiting with a friendly message on failure."""
    adapter = DockerAdapter()
    if not adapter.is_available():
        fail(
            "Cannot reach the Docker daemon. Check that Docker is running and that you "
            "have permission to access the Docker socket."
        )
    return adapter
