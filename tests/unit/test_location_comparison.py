"""Unit tests for the location comparison strategy (AUT-FR-9, AUT-FR-14)."""

import pytest

from briefcam_automation.models.character import LocationComparison
from briefcam_automation.services.location import compare_locations

from .conftest import CharacterFactory

CITADEL = {"name": "Citadel of Ricks", "url": "https://rm.example.test/api/location/3"}
EARTH = {"name": "Earth (C-137)", "url": "https://rm.example.test/api/location/1"}
ABADANGO = {"name": "Abadango", "url": "https://rm.example.test/api/location/2"}
UNKNOWN = {"name": "unknown", "url": ""}
SAME_NAME_OTHER_URL = {"name": "Citadel of Ricks", "url": "https://rm.example.test/api/location/99"}


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        pytest.param(CITADEL, CITADEL, LocationComparison.SAME, id="same-url"),
        pytest.param(CITADEL, EARTH, LocationComparison.DIFFERENT, id="different-url"),
        pytest.param(EARTH, ABADANGO, LocationComparison.DIFFERENT, id="different-url-2"),
        pytest.param(
            CITADEL, SAME_NAME_OTHER_URL, LocationComparison.DIFFERENT, id="same-name-other-url"
        ),
        pytest.param(UNKNOWN, UNKNOWN, LocationComparison.UNDETERMINED, id="both-unknown"),
        pytest.param(CITADEL, UNKNOWN, LocationComparison.UNDETERMINED, id="second-unknown"),
        pytest.param(UNKNOWN, CITADEL, LocationComparison.UNDETERMINED, id="first-unknown"),
        pytest.param(
            {"name": "Unknown", "url": CITADEL["url"]},
            CITADEL,
            LocationComparison.UNDETERMINED,
            id="unknown-name-case-insensitive",
        ),
        pytest.param(
            {"name": "Somewhere", "url": ""},
            CITADEL,
            LocationComparison.UNDETERMINED,
            id="empty-url",
        ),
    ],
)
def test_compare_locations(
    make_character: CharacterFactory,
    first: dict[str, str],
    second: dict[str, str],
    expected: LocationComparison,
) -> None:
    result = compare_locations(
        make_character(1, location=first), make_character(2, location=second)
    )

    assert result is expected
