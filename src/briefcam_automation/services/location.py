"""Location comparison strategy.

Locations are compared by ``url``, the API's unique location identifier (names can repeat).
If either location is unknown (name ``unknown`` or empty url) the result is
``UNDETERMINED``: two unknown locations are never evidence of a shared location.
"""

from briefcam_automation.models.character import (
    UNKNOWN_LOCATION_NAME,
    Character,
    LocationComparison,
    LocationRef,
)


def _is_known(location: LocationRef) -> bool:
    return bool(location.url) and location.name.strip().lower() != UNKNOWN_LOCATION_NAME


def compare_locations(first: Character, second: Character) -> LocationComparison:
    """Compare where two characters are located."""
    if not (_is_known(first.location) and _is_known(second.location)):
        return LocationComparison.UNDETERMINED
    if first.location.url == second.location.url:
        return LocationComparison.SAME
    return LocationComparison.DIFFERENT
