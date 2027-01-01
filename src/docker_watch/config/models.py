"""Configuration models, loading and the default file template.

Secrets are never required to live in the configuration file. Every secret
field may be supplied through an environment variable instead, and the loader
expands ``${VAR}`` placeholders so that a file can be committed safely.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from docker_watch.domain.models import Threshold
from docker_watch.security.runtime import ensure_private_directory, restrict_file

CONFIG_DIR_NAME = ".docker-watch"
CONFIG_FILE_NAME = "config.yaml"
HISTORY_FILE_NAME = "history.db"
PID_FILE_NAME = "dwatch.pid"
LOG_FILE_NAME = "daemon.log"

_ENV_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")

#: Values shorter than this are masked completely rather than partially.
MASK_MIN_LENGTH = 8


class TelegramSettings(BaseModel):
    """Telegram Bot API credentials."""

    model_config = ConfigDict(extra="forbid")

    token: str = Field(default="", description="Bot token, or ${VAR} placeholder")
    chat_id: str = Field(default="", description="Target chat identifier")

    @field_validator("chat_id", mode="before")
    @classmethod
    def _stringify_chat_id(cls, value: object) -> object:
        """Accept a numeric chat id, which YAML parses as an integer."""
        if isinstance(value, bool):
            raise ValueError("chat_id must be a string or a number")
        if isinstance(value, int):
            return str(value)
        return value

    @property
    def is_configured(self) -> bool:
        """Return True when both required values are present and resolved."""
        return bool(self.token and self.chat_id)


class DiscordSettings(BaseModel):
    """Discord webhook settings."""

    model_config = ConfigDict(extra="forbid")

    webhook_url: str = Field(default="", description="Webhook URL, or ${VAR} placeholder")

    @property
    def is_configured(self) -> bool:
        """Return True when a webhook URL is present and resolved."""
        return bool(self.webhook_url)


class NotifySettings(BaseModel):
    """Alert channels. At least one may be enabled."""

    model_config = ConfigDict(extra="forbid")

    telegram: TelegramSettings | None = None
    discord: DiscordSettings | None = None

    @property
    def has_channel(self) -> bool:
        """Return True when at least one channel is fully configured."""
        telegram_ok = self.telegram is not None and self.telegram.is_configured
        discord_ok = self.discord is not None and self.discord.is_configured
        return telegram_ok or discord_ok


class Config(BaseModel):
    """Root configuration model."""

    model_config = ConfigDict(extra="forbid")

    thresholds: Threshold = Field(default_factory=Threshold)
    cooldown_minutes: int = Field(default=10, ge=1, le=1440)
    poll_seconds: int = Field(default=10, ge=2, le=3600)
    auto_heal: bool = False
    max_restarts: int = Field(default=3, ge=1, le=10)
    heal_delay_seconds: int = Field(default=10, ge=0, le=300)
    heal_reset_minutes: int = Field(default=30, ge=1, le=1440)
    history_retention_days: int = Field(default=30, ge=1, le=3650)
    history_max_rows: int = Field(default=5000, ge=1, le=100000)
    notify: NotifySettings = Field(default_factory=NotifySettings)

    @property
    def config_dir(self) -> Path:
        """Return the directory holding the runtime state."""
        return Path.home() / CONFIG_DIR_NAME

    @property
    def config_path(self) -> Path:
        """Return the path of the configuration file."""
        return self.config_dir / CONFIG_FILE_NAME


DEFAULT_YAML = """\
# Docker Watch configuration
#
# Secrets must NOT be written here. Reference them from the environment
# instead, for example:
#
#   export TG_TOKEN="123456:ABC..."
#   export DISCORD_WEBHOOK="https://discord.com/api/webhooks/..."
#
# Any ${VARIABLE} placeholder below is resolved from the environment at load
# time and never written back to this file.

thresholds:
  cpu_percent: 80
  memory_percent: 90

cooldown_minutes: 10
poll_seconds: 10

auto_heal: false
max_restarts: 3
heal_delay_seconds: 10
heal_reset_minutes: 30
history_retention_days: 30
history_max_rows: 5000

notify:
  telegram:
    token: "${TG_TOKEN}"
    chat_id: "${TG_CHAT_ID}"
  # discord:
  #   webhook_url: "${DISCORD_WEBHOOK}"
"""


def home_dir() -> Path:
    """Return the directory used for runtime state."""
    return Path.home() / CONFIG_DIR_NAME


def config_path() -> Path:
    """Return the path of the configuration file."""
    return home_dir() / CONFIG_FILE_NAME


def expand_env_values(raw: str) -> str:
    """Replace ``${VAR}`` placeholders with the matching environment value.

    A placeholder whose variable is not set is left untouched so that the
    user can see which value is missing.
    """
    return _ENV_PATTERN.sub(lambda match: os.environ.get(match.group(1), match.group(0)), raw)


def load_config(path: Path | None = None) -> Config:
    """Load the configuration, falling back to defaults when absent.

    Raises SystemExit with a readable message when the file exists but is
    invalid, because a typo in the config should not be silently ignored.
    """
    target = path or config_path()

    if not target.exists():
        return Config()

    raw = target.read_text(encoding="utf-8")
    expanded = expand_env_values(raw)

    try:
        parsed = yaml.safe_load(expanded) or {}
    except yaml.YAMLError as exc:
        raise SystemExit(f"Config error in {target}: invalid YAML\n{exc}") from exc

    if not isinstance(parsed, dict):
        raise SystemExit(f"Config error in {target}: expected a mapping at the top level")

    try:
        return Config.model_validate(parsed)
    except ValidationError as exc:
        raise SystemExit(f"Config error in {target}:\n{_format_validation_error(exc)}") from exc


def write_default_config(path: Path | None = None, force: bool = False) -> Path:
    """Create the default configuration file and return its path."""
    target = path or config_path()
    ensure_private_directory(target.parent)

    if target.exists() and not force:
        raise SystemExit(f"{target} already exists. Use --force to overwrite it.")

    target.write_text(DEFAULT_YAML, encoding="utf-8")
    restrict_file(target)
    return target


def _format_validation_error(error: ValidationError) -> str:
    """Render a Pydantic validation error in a form a user can act on."""
    lines: list[str] = []
    for detail in error.errors():
        location = ".".join(str(part) for part in detail["loc"]) or "<root>"
        lines.append(f"  - {location}: {detail['msg']}")
    return "\n".join(lines)


def redacted_config(config: Config) -> dict[str, Any]:
    """Return a JSON-safe view of the configuration with secrets masked."""
    notify: dict[str, Any] = {}
    if config.notify.telegram is not None:
        notify["telegram"] = {
            "token": _mask(config.notify.telegram.token),
            "chat_id": config.notify.telegram.chat_id,
        }
    if config.notify.discord is not None:
        notify["discord"] = {"webhook_url": _mask(config.notify.discord.webhook_url)}

    return {
        "thresholds": {
            "cpu_percent": config.thresholds.cpu_percent,
            "memory_percent": config.thresholds.memory_percent,
        },
        "cooldown_minutes": config.cooldown_minutes,
        "poll_seconds": config.poll_seconds,
        "auto_heal": config.auto_heal,
        "max_restarts": config.max_restarts,
        "heal_delay_seconds": config.heal_delay_seconds,
        "heal_reset_minutes": config.heal_reset_minutes,
        "history_retention_days": config.history_retention_days,
        "history_max_rows": config.history_max_rows,
        "notify": notify,
    }


def _mask(value: str) -> str:
    """Mask a secret, keeping only a short prefix for identification."""
    if not value:
        return ""
    if len(value) <= MASK_MIN_LENGTH:
        return "*" * len(value)
    return f"{value[:4]}...{value[-2:]}"
