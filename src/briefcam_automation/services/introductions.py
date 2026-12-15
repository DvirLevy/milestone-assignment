"""Human-readable introductions and the introductions file."""

import logging
from pathlib import Path

from briefcam_automation.exceptions import ArtifactError
from briefcam_automation.models.character import (
    UNKNOWN_LOCATION_NAME,
    Character,
    LocationComparison,
)

logger = logging.getLogger(__name__)

INTRODUCTIONS_FILENAME = "characters_introduction.txt"

_COMPARISON_TEXT = {
    LocationComparison.SAME: "{first} and {second} are in the SAME location: {place}.",
    LocationComparison.DIFFERENT: "{first} and {second} are in DIFFERENT locations: "
    "{first_place} vs {second_place}.",
    LocationComparison.UNDETERMINED: "Whether {first} and {second} share a location is "
    "UNDETERMINED: at least one location is unknown.",
}


def _place(character: Character) -> str:
    name = character.location.name
    return "an unknown location" if name.strip().lower() == UNKNOWN_LOCATION_NAME else name


def _with_article(noun: str) -> str:
    return f"{'an' if noun[:1].lower() in 'aeiou' else 'a'} {noun}"


def introduce(character: Character) -> str:
    """Build a readable introduction from a character's attributes."""
    status = character.status.lower()
    status_text = "of unknown status" if status == "unknown" else status
    return (
        f"Hi, I'm {character.name}. I'm {_with_article(character.species)} ({status_text}) "
        f"and you can find me at {_place(character)}. "
        f"My picture: {character.image}"
    )


def describe_comparison(first: Character, second: Character, comparison: LocationComparison) -> str:
    """Describe the location comparison result in one sentence."""
    return _COMPARISON_TEXT[comparison].format(
        first=first.name,
        second=second.name,
        place=_place(first),
        first_place=_place(first),
        second_place=_place(second),
    )


def render_report(first: Character, second: Character, comparison: LocationComparison) -> str:
    """Render both introductions followed by the comparison result."""
    return "\n".join(
        [
            introduce(first),
            introduce(second),
            "",
            describe_comparison(first, second, comparison),
            "",
        ]
    )


def write_report(directory: Path, text: str) -> Path:
    """Write the introductions file into ``directory`` and return its path.

    Raises:
        ArtifactError: The file could not be written.
    """
    path = directory / INTRODUCTIONS_FILENAME
    try:
        directory.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    except OSError as exc:
        raise ArtifactError(f"Could not write {path}") from exc
    logger.info("Wrote introductions to %s", path)
    return path
