"""Tests for the HTTP notifier.

The HTTP client is replaced so no network traffic is produced.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from docker_watch.adapters.http_notifier import HttpNotifier
from docker_watch.config.models import Config

#: A fake Telegram token shaped like a real one; it grants access to nothing.
FAKE_TOKEN = "123456789:AAFakeTokenValueForTestsOnly000000"


class FakeClient:
    """Stands in for httpx.Client."""

    def __init__(self, status_code: int = 200, raise_error: Exception | None = None) -> None:
        self.status_code = status_code
        self.raise_error = raise_error
        self.requests: list[dict[str, Any]] = []

    def __enter__(self) -> FakeClient:
        """Enter the context manager."""
        return self

    def __exit__(self, *args: object) -> None:
        """Leave the context manager."""
        return

    def post(self, url: str, json: dict[str, Any], **kwargs: Any) -> httpx.Response:
        """Record the request and return the configured outcome."""
        self.requests.append({"url": url, "json": json, "timeout": kwargs.get("timeout")})
        if self.raise_error is not None:
            raise self.raise_error
        return httpx.Response(self.status_code, request=httpx.Request("POST", url))


def make_telegram_config() -> Config:
    """Return a configuration with a Telegram channel."""
    return Config(
        notify={"telegram": {"token": FAKE_TOKEN, "chat_id": "42"}},
    )


def patch_client(monkeypatch: pytest.MonkeyPatch, client: FakeClient) -> None:
    """Route every HTTP client creation to the fake."""
    monkeypatch.setattr("docker_watch.adapters.http_notifier.httpx.Client", lambda **kwargs: client)


def test_telegram_message_is_sent(monkeypatch: pytest.MonkeyPatch) -> None:
    client = FakeClient()
    patch_client(monkeypatch, client)

    result = HttpNotifier(make_telegram_config()).send_all("hello")

    assert len(result) == 1
    assert result[0].sent is True
    assert result[0].channel == "telegram"
    assert client.requests[0]["json"] == {"chat_id": "42", "text": "hello"}


def test_the_token_is_not_placed_in_the_query_string(monkeypatch: pytest.MonkeyPatch) -> None:
    client = FakeClient()
    patch_client(monkeypatch, client)

    HttpNotifier(make_telegram_config()).send_all("hello")

    url = client.requests[0]["url"]
    assert url.endswith("/sendMessage")
    assert "chat_id" not in url


def test_a_failing_request_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    client = FakeClient(status_code=500)
    patch_client(monkeypatch, client)

    result = HttpNotifier(make_telegram_config()).send_all("hello")

    assert result[0].sent is False
    assert result[0].error is not None


def test_a_network_error_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    client = FakeClient(raise_error=httpx.ConnectError("refused"))
    patch_client(monkeypatch, client)

    result = HttpNotifier(make_telegram_config()).send_all("hello")

    assert result[0].sent is False


def test_no_channel_means_no_request(monkeypatch: pytest.MonkeyPatch) -> None:
    client = FakeClient()
    patch_client(monkeypatch, client)

    results = HttpNotifier(Config()).send_all("hello")

    assert results == []
    assert client.requests == []


def test_discord_message_is_truncated(monkeypatch: pytest.MonkeyPatch) -> None:
    client = FakeClient()
    patch_client(monkeypatch, client)

    config = Config(notify={"discord": {"webhook_url": "https://discord.com/api/webhooks/1/abc"}})
    HttpNotifier(config).send_all("x" * 5000)

    assert len(client.requests[0]["json"]["content"]) <= 1900


def test_both_channels_are_used(monkeypatch: pytest.MonkeyPatch) -> None:
    client = FakeClient()
    patch_client(monkeypatch, client)

    config = Config(
        notify={
            "telegram": {"token": FAKE_TOKEN, "chat_id": "42"},
            "discord": {"webhook_url": "https://discord.com/api/webhooks/1/abc"},
        }
    )
    results = HttpNotifier(config).send_all("hello")

    assert len(results) == 2
    assert all(result.sent for result in results)


def test_the_error_message_does_not_leak_the_token(monkeypatch: pytest.MonkeyPatch) -> None:
    client = FakeClient(raise_error=httpx.ConnectError(f"failed for {FAKE_TOKEN}"))
    patch_client(monkeypatch, client)

    result = HttpNotifier(make_telegram_config()).send_all("hello")[0]

    assert result.error is not None
    assert "AAFakeTokenValueForTestsOnly000000" not in result.error


def test_send_returns_true_when_a_channel_accepts(monkeypatch: pytest.MonkeyPatch) -> None:
    patch_client(monkeypatch, FakeClient())
    assert HttpNotifier(make_telegram_config()).send("hello") is True


def test_send_returns_false_when_no_channel_is_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    patch_client(monkeypatch, FakeClient())
    assert HttpNotifier(Config()).send("hello") is False
