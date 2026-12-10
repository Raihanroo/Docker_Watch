"""``dwatch init`` - create the default configuration file."""

from __future__ import annotations

import typer

from docker_watch.config.models import write_default_config


def init(
    force: bool = typer.Option(False, "--force", "-f", help="Overwrite an existing config file."),
) -> None:
    """Create a default configuration file."""
    path = write_default_config(force=force)
    typer.echo(f"Created {path}")
    typer.echo("Set your notification credentials as environment variables, for example:")
    typer.echo('  export TG_TOKEN="..."')
    typer.echo('  export TG_CHAT_ID="..."')
