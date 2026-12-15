"""Screenshot capture with filesystem-safe, UTC-timestamped names."""

import logging
import re
from datetime import UTC, datetime
from pathlib import Path

from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.remote.webelement import WebElement

from briefcam_automation.exceptions import ArtifactError

logger = logging.getLogger(__name__)

MAX_NAME_LENGTH = 120
TIMESTAMP_FORMAT = "%Y%m%dT%H%M%SZ"
_UNSAFE_CHARS = re.compile(r"[^A-Za-z0-9_]")
_WHITESPACE = re.compile(r"\s+")
_TEST_ID_SEPARATORS = re.compile(r"[/\\:.\[\]]+")


def sanitize_name(name: str) -> str:
    """Keep letters and digits, turn whitespace into ``_`` and drop everything else."""
    underscored = _WHITESPACE.sub("_", name.strip())
    return _UNSAFE_CHARS.sub("", underscored)[:MAX_NAME_LENGTH] or "unnamed"


def utc_timestamp(now: datetime | None = None) -> str:
    """Filesystem-safe UTC timestamp, e.g. ``20261215T103000Z``."""
    return (now or datetime.now(UTC)).astimezone(UTC).strftime(TIMESTAMP_FORMAT)


def character_screenshot_path(
    directory: Path, name: str, character_id: int, now: datetime | None = None
) -> Path:
    """Return ``<directory>/<Name>-<id>-<timestamp>.png``."""
    return directory / f"{sanitize_name(name)}-{character_id}-{utc_timestamp(now)}.png"


def failure_screenshot_path(directory: Path, test_id: str, now: datetime | None = None) -> Path:
    """Return ``<directory>/FAILED_<test>-<timestamp>.png``."""
    readable_id = _TEST_ID_SEPARATORS.sub("_", test_id)
    return directory / f"FAILED_{sanitize_name(readable_id)}-{utc_timestamp(now)}.png"


def save_screenshot(driver: WebDriver, path: Path) -> Path:
    """Save a viewport screenshot to ``path``."""
    _ensure_parent(path)
    if not driver.save_screenshot(str(path)):
        raise ArtifactError(f"Could not save screenshot to {path}")
    logger.info("Screenshot saved: %s", path)
    return path


def save_element_screenshot(element: WebElement, path: Path) -> Path:
    """Save a screenshot of a single element to ``path``."""
    _ensure_parent(path)
    if not element.screenshot(str(path)):
        raise ArtifactError(f"Could not save element screenshot to {path}")
    logger.info("Element screenshot saved: %s", path)
    return path


def _ensure_parent(path: Path) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ArtifactError(f"Could not create screenshot directory {path.parent}") from exc
