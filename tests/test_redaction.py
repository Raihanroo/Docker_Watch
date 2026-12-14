"""Tests for the secret redaction helpers."""

from __future__ import annotations

from docker_watch.security.redaction import mask_secret, redact


def test_telegram_token_is_redacted() -> None:
    text = "failed to call https://api.telegram.org/bot123456789:abcdefghijklmnopqrstuv/sendMessage"
    result = redact(text)
    assert "abcdefghijklmnopqrstuv" not in result
    assert "[REDACTED]" in result


def test_a_bare_telegram_token_is_redacted() -> None:
    result = redact("failed for 123456789:AAFakeTokenValueForTestsOnly000000")
    assert "AAFakeTokenValueForTestsOnly000000" not in result


def test_an_ordinary_timestamp_is_not_redacted() -> None:
    assert redact("2026-01-01T12:00:00 started") == "2026-01-01T12:00:00 started"


def test_an_exit_code_is_not_redacted() -> None:
    assert redact("container exited with code 137") == "container exited with code 137"


def test_discord_webhook_is_redacted() -> None:
    text = "post to https://discord.com/api/webhooks/123456789/abcdefghijklmnopqrstuvwxyz0123"
    result = redact(text)
    assert "abcdefghijklmnopqrstuvwxyz0123" not in result


def test_github_token_is_redacted() -> None:
    assert "ghp_" not in redact("token ghp_abcdefghijklmnopqrstuvwxyz0123456789")


def test_aws_key_is_redacted() -> None:
    assert "AKIAIOSFODNN7EXAMPLE" not in redact("AKIAIOSFODNN7EXAMPLE")


def test_secret_assignment_is_redacted() -> None:
    result = redact('api_key = "s3cr3tvalue12345"')
    assert "s3cr3tvalue12345" not in result


def test_password_assignment_is_redacted() -> None:
    result = redact('password: "hunter2hunter2"')
    assert "hunter2hunter2" not in result


def test_a_quoted_token_assignment_is_redacted() -> None:
    """A quoted value must be redacted as well as an unquoted one."""
    result = redact('token="sample"')
    assert "sample" not in result
    assert "[REDACTED]" in result


def test_a_quoted_token_assignment_keeps_the_closing_quote() -> None:
    """The closing quote of the value must survive the replacement."""
    result = redact('token="sample"')
    assert result == 'token="[REDACTED]"'


def test_a_single_quoted_token_assignment_is_redacted() -> None:
    result = redact("token='sample'")
    assert "sample" not in result
    assert result == "token='[REDACTED]'"


def test_an_unquoted_token_assignment_is_redacted() -> None:
    result = redact("token=sample")
    assert "sample" not in result


def test_a_secret_assignment_keeps_the_closing_quote() -> None:
    """The value is replaced without leaving a stray bracket behind."""
    result = redact('api_key = "s3cr3tvalue12345"')
    assert result == 'api_key = "[REDACTED]"'


def test_a_password_assignment_keeps_the_closing_quote() -> None:
    result = redact('password: "hunter2hunter2"')
    assert result == 'password: "[REDACTED]"'


def test_a_secret_assignment_with_a_single_quote_is_redacted() -> None:
    result = redact("secret='mysecretvalue'")
    assert "mysecretvalue" not in result
    assert result == "secret='[REDACTED]'"


def test_ordinary_text_is_untouched() -> None:
    assert redact("everything is fine") == "everything is fine"


def test_empty_text_is_handled() -> None:
    assert redact("") == ""


def test_mask_secret_keeps_a_short_prefix() -> None:
    masked = mask_secret("1234567890abcdef")
    assert masked.startswith("1234")
    assert "abcdef" not in masked


def test_mask_secret_hides_short_values_completely() -> None:
    assert mask_secret("short") == "*****"


def test_mask_secret_handles_empty_value() -> None:
    assert mask_secret("") == ""
