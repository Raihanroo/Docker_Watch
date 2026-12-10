"""Tests for configuration loading and secret handling."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from docker_watch.config.models import (
    Config,
    expand_env_values,
    load_config,
    redacted_config,
    write_default_config,
)

#: A fake token used only in tests; it grants access to nothing.
TEST_TOKEN = "123456:fake-token-for-tests"


def test_defaults_when_no_file_exists(tmp_path: Path) -> None:
    config = load_config(tmp_path / "missing.yaml")
    assert config.thresholds.cpu_percent == 80.0
    assert config.thresholds.memory_percent == 90.0
    assert config.cooldown_minutes == 10
    assert config.auto_heal is False
    assert config.max_restarts == 3


def test_invalid_threshold_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Config(thresholds={"cpu_percent": 500})


def test_unknown_key_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Config(unexpected_key=1)


def test_missing_file_yields_valid_config(tmp_path: Path) -> None:
    config = load_config(tmp_path / "nope.yaml")
    assert isinstance(config, Config)


def test_valid_file_is_loaded(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text("thresholds:\n  cpu_percent: 50\nauto_heal: true\n", encoding="utf-8")
    config = load_config(path)
    assert config.thresholds.cpu_percent == 50.0
    assert config.auto_heal is True


def test_invalid_yaml_gives_a_readable_error(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text("thresholds: [unclosed\n", encoding="utf-8")
    with pytest.raises(SystemExit) as excinfo:
        load_config(path)
    assert "invalid YAML" in str(excinfo.value)


def test_out_of_range_value_gives_a_readable_error(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text("cooldown_minutes: 99999\n", encoding="utf-8")
    with pytest.raises(SystemExit) as excinfo:
        load_config(path)
    assert "cooldown_minutes" in str(excinfo.value)


def test_non_mapping_file_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    path.write_text("- one\n- two\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        load_config(path)


def test_env_placeholders_are_expanded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TG_TOKEN", TEST_TOKEN)
    assert expand_env_values("token: ${TG_TOKEN}") == f"token: {TEST_TOKEN}"


def test_unset_placeholder_is_left_intact(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NOT_SET_ANYWHERE", raising=False)
    assert expand_env_values("${NOT_SET_ANYWHERE}") == "${NOT_SET_ANYWHERE}"


def test_secret_is_resolved_from_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TG_TOKEN", TEST_TOKEN)
    monkeypatch.setenv("TG_CHAT_ID", "999")
    path = tmp_path / "config.yaml"
    path.write_text(
        "notify:\n  telegram:\n    token: ${TG_TOKEN}\n    chat_id: ${TG_CHAT_ID}\n",
        encoding="utf-8",
    )
    config = load_config(path)
    assert config.notify.telegram is not None
    assert config.notify.telegram.token == TEST_TOKEN
    assert config.notify.telegram.is_configured is True


def test_default_config_is_written(tmp_path: Path) -> None:
    path = write_default_config(tmp_path / "config.yaml")
    assert path.exists()
    assert "${TG_TOKEN}" in path.read_text(encoding="utf-8")


def test_existing_config_is_not_overwritten(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    write_default_config(path)
    with pytest.raises(SystemExit):
        write_default_config(path)


def test_force_overwrites_the_config(tmp_path: Path) -> None:
    path = tmp_path / "config.yaml"
    write_default_config(path)
    write_default_config(path, force=True)


def test_default_config_parses_as_valid(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TG_TOKEN", TEST_TOKEN)
    monkeypatch.setenv("TG_CHAT_ID", "999")
    path = write_default_config(tmp_path / "config.yaml")
    config = load_config(path)
    assert config.thresholds.cpu_percent == 80.0


def test_redacted_view_masks_the_token() -> None:
    config = Config(
        notify={
            "telegram": {"token": "1234567890:abcdefghijklmnop", "chat_id": "42"},
        }
    )
    view = redacted_config(config)
    token = view["notify"]["telegram"]["token"]
    assert "abcdefghijklmnop" not in token
    assert token.startswith("1234")
