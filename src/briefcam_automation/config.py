"""Centralized, validated configuration.

Values are loaded from ``.env.<environment>`` (committed, non-secret), then
``.env.<environment>.local`` (git-ignored), and are overridden by real ``AUTOMATION_*``
environment variables. The environment is selected by the ``--env`` pytest option or the
``AUTOMATION_ENV`` variable.
"""

import os
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, HttpUrl, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from briefcam_automation.exceptions import ConfigurationError, format_validation_error

ENV_PREFIX = "AUTOMATION_"
ENV_SELECTOR_VARIABLE = f"{ENV_PREFIX}ENV"
DEFAULT_ENVIRONMENT = "dev"
# Correct for an editable install (`pip install -e .`): src/briefcam_automation/config.py -> root.
PROJECT_ROOT = Path(__file__).resolve().parents[2]

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class Environment(StrEnum):
    """Supported target environments."""

    DEV = "dev"
    TEST = "test"


class Settings(BaseSettings):
    """Validated runtime configuration (immutable)."""

    model_config = SettingsConfigDict(
        env_prefix=ENV_PREFIX,
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    env: Environment

    api_base_url: HttpUrl = HttpUrl("https://rickandmortyapi.com/api")
    http_connect_timeout: float = Field(default=5.0, gt=0)
    http_read_timeout: float = Field(default=30.0, gt=0)
    http_max_retries: int = Field(default=3, ge=0, le=10)
    http_backoff_factor: float = Field(default=0.5, ge=0)
    http_backoff_max: float = Field(default=30.0, gt=0)

    min_episode_characters: int = Field(default=30, ge=2)
    random_seed: int | None = None

    browser: Literal["chrome"] = "chrome"
    headless: bool = True
    window_width: int = Field(default=1920, gt=0)
    window_height: int = Field(default=1080, gt=0)
    page_load_timeout: float = Field(default=30.0, gt=0)
    explicit_wait_timeout: float = Field(default=10.0, gt=0)
    chrome_binary: Path | None = None
    chromedriver_path: Path | None = None
    chrome_no_sandbox: bool = False

    log_level: LogLevel = "INFO"
    artifacts_dir: Path = PROJECT_ROOT / "artifacts"
    pipeline_run_id: str | None = None

    @property
    def screenshots_dir(self) -> Path:
        """Directory for screenshots."""
        return self.artifacts_dir / "screenshots"

    @property
    def logs_dir(self) -> Path:
        """Directory for execution logs."""
        return self.artifacts_dir / "logs"

    @property
    def reports_dir(self) -> Path:
        """Directory for test reports."""
        return self.artifacts_dir / "reports"


def load_settings(
    environment: str | None = None,
    *,
    env_dir: Path = PROJECT_ROOT,
    **overrides: Any,
) -> Settings:
    """Load and validate settings for the selected environment.

    Args:
        environment: Environment name; falls back to ``AUTOMATION_ENV``, then ``dev``.
        env_dir: Directory containing the ``.env.<environment>`` files.
        **overrides: Explicit values that take precedence over every other source.

    Raises:
        ConfigurationError: The environment file is missing or a value is invalid.
    """
    selected = (environment or os.getenv(ENV_SELECTOR_VARIABLE) or DEFAULT_ENVIRONMENT).lower()
    env_file = env_dir / f".env.{selected}"
    if not env_file.is_file():
        raise ConfigurationError(f"Environment file for '{selected}' not found: {env_file}")

    local_env_file = env_dir / f".env.{selected}.local"
    try:
        return Settings(_env_file=(env_file, local_env_file), env=selected, **overrides)
    except ValidationError as exc:
        raise ConfigurationError(
            f"Invalid configuration for environment '{selected}':\n{format_validation_error(exc)}"
        ) from exc
