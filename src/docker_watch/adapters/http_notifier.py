"""HTTP notifier.

Delivers alert messages to Telegram and Discord. Secrets are never placed in
a log line, and every request has an explicit timeout so a hung endpoint
cannot stall the daemon.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import httpx

from docker_watch.config.models import Config
from docker_watch.ports.protocols import NotificationResult
from docker_watch.security.redaction import redact

logger = logging.getLogger(__name__)

TELEGRAM_API = "https://api.telegram.org/bot{token}/sendMessage"
DISCORD_MAX_CONTENT = 1900
REQUEST_TIMEOUT_SECONDS = 10.0


class HttpNotifier:
    """Sends alert messages to the configured channels."""

    def __init__(self, config: Config, timeout: float = REQUEST_TIMEOUT_SECONDS) -> None:
        """Create the notifier for the given configuration."""
        self._config = config
        self._timeout = timeout

    def channels(self) -> list[str]:
        """Return every fully configured notification channel."""
        configured: list[str] = []
        telegram = self._config.notify.telegram
        discord = self._config.notify.discord
        if telegram is not None and telegram.is_configured:
            configured.append("telegram")
        if discord is not None and discord.is_configured:
            configured.append("discord")
        return configured

    def send_all(
        self, message: str, channels: Sequence[str] | None = None
    ) -> list[NotificationResult]:
        """Send the message to the selected channels and report each outcome."""
        results: list[NotificationResult] = []
        telegram = self._config.notify.telegram
        discord = self._config.notify.discord
        selected = set(channels) if channels is not None else set(self.channels())

        if telegram is not None and telegram.is_configured and "telegram" in selected:
            results.append(self._send_telegram(telegram.token, telegram.chat_id, message))

        if discord is not None and discord.is_configured and "discord" in selected:
            results.append(self._send_discord(discord.webhook_url, message))

        return results

    def send(self, message: str) -> bool:
        """Send to every configured channel and report partial success."""
        return any(result.sent for result in self.send_all(message))

    def _send_telegram(self, token: str, chat_id: str, message: str) -> NotificationResult:
        """Deliver a message through the Telegram Bot API."""
        url = TELEGRAM_API.format(token=token)
        try:
            with httpx.Client(timeout=self._timeout, follow_redirects=False) as client:
                response = client.post(url, json={"chat_id": chat_id, "text": message})
            response.raise_for_status()
        except httpx.HTTPError as exc:
            error = redact(str(exc))
            logger.warning("Telegram delivery failed: %s", error)
            return NotificationResult(sent=False, channel="telegram", error=error)
        return NotificationResult(sent=True, channel="telegram")

    def _send_discord(self, webhook_url: str, message: str) -> NotificationResult:
        """Deliver a message through a Discord webhook."""
        try:
            with httpx.Client(timeout=self._timeout, follow_redirects=False) as client:
                response = client.post(webhook_url, json={"content": message[:DISCORD_MAX_CONTENT]})
            response.raise_for_status()
        except httpx.HTTPError as exc:
            error = redact(str(exc))
            logger.warning("Discord delivery failed: %s", error)
            return NotificationResult(sent=False, channel="discord", error=error)
        return NotificationResult(sent=True, channel="discord")
