"""Unit tests for screenshot naming."""

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from briefcam_automation.utils.screenshots import (
    character_screenshot_path,
    failure_screenshot_path,
    sanitize_name,
)

NOW = datetime(2026, 12, 15, 10, 30, 0, tzinfo=UTC)


def test_character_screenshot_follows_naming_convention(tmp_path: Path) -> None:
    path = character_screenshot_path(tmp_path, "Rick Sanchez", 1, NOW)

    assert path == tmp_path / "Rick_Sanchez-1-20261215T103000Z.png"


def test_timestamp_is_converted_to_utc(tmp_path: Path) -> None:
    local = NOW.astimezone(timezone(timedelta(hours=2)))

    path = character_screenshot_path(tmp_path, "Rick", 1, local)

    assert path.name == "Rick-1-20261215T103000Z.png"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Mr. Poopybutthole/2: X", "Mr_Poopybutthole2_X"),
        ("  Birdperson  ", "Birdperson"),
        ("Summer\tSmith", "Summer_Smith"),
        ("///", "unnamed"),
    ],
)
def test_sanitize_name(raw: str, expected: str) -> None:
    assert sanitize_name(raw) == expected


def test_failure_screenshot_is_filesystem_safe(tmp_path: Path) -> None:
    path = failure_screenshot_path(tmp_path, "tests/ui/test_x.py::test_y[a b]", NOW)

    assert path.parent == tmp_path
    assert path.name == "FAILED_tests_ui_test_x_py_test_y_a_b_-20261215T103000Z.png"
    assert "/" not in path.name
    assert path.suffix == ".png"
