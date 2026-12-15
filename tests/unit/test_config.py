"""Unit tests for configuration loading."""

import os
from pathlib import Path

import pytest

from briefcam_automation.config import Environment, load_settings
from briefcam_automation.exceptions import ConfigurationError

VALID_ENV_FILE = "AUTOMATION_API_BASE_URL=https://api.example.test\nAUTOMATION_HEADLESS=true\n"


@pytest.fixture(autouse=True)
def _clean_automation_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in list(os.environ):
        if name.startswith("AUTOMATION_"):
            monkeypatch.delenv(name)


@pytest.fixture
def env_dir(tmp_path: Path) -> Path:
    (tmp_path / ".env.test").write_text(VALID_ENV_FILE, encoding="utf-8")
    return tmp_path


def test_loads_values_from_environment_file(env_dir: Path) -> None:
    settings = load_settings("test", env_dir=env_dir)

    assert settings.env is Environment.TEST
    assert str(settings.api_base_url).startswith("https://api.example.test")
    assert settings.headless is True


def test_environment_variable_overrides_file(
    env_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AUTOMATION_HEADLESS", "false")

    settings = load_settings("test", env_dir=env_dir)

    assert settings.headless is False


def test_local_file_overrides_committed_file(env_dir: Path) -> None:
    (env_dir / ".env.test.local").write_text(
        "AUTOMATION_MIN_EPISODE_CHARACTERS=12\n", encoding="utf-8"
    )

    settings = load_settings("test", env_dir=env_dir)

    assert settings.min_episode_characters == 12


def test_defaults_match_the_assignment(env_dir: Path) -> None:
    settings = load_settings("test", env_dir=env_dir)

    assert settings.min_episode_characters == 30
    assert settings.random_seed is None


def test_missing_environment_file_raises(env_dir: Path) -> None:
    with pytest.raises(ConfigurationError, match="not found"):
        load_settings("stage", env_dir=env_dir)


def test_invalid_value_raises_without_echoing_input(
    env_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AUTOMATION_HTTP_READ_TIMEOUT", "-1")

    with pytest.raises(ConfigurationError, match="http_read_timeout") as error:
        load_settings("test", env_dir=env_dir)

    assert "-1" not in str(error.value)
