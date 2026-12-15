"""Unit tests for introductions and the output file (AUT-FR-7, AUT-FR-8)."""

from pathlib import Path

import pytest

from briefcam_automation.exceptions import ArtifactError
from briefcam_automation.models.character import LocationComparison
from briefcam_automation.services.introductions import (
    INTRODUCTIONS_FILENAME,
    describe_comparison,
    introduce,
    render_report,
    write_report,
)

from .conftest import CharacterFactory


def test_introduction_contains_name_status_species_and_location(
    make_character: CharacterFactory,
) -> None:
    rick = make_character(
        1,
        name="Rick Sanchez",
        status="Alive",
        species="Human",
        location={"name": "Citadel of Ricks", "url": "https://x.test/location/3"},
    )

    text = introduce(rick)

    for expected in ("Rick Sanchez", "alive", "Human", "Citadel of Ricks"):
        assert expected in text


@pytest.mark.parametrize(("species", "article"), [("Alien", "an Alien"), ("Human", "a Human")])
def test_introduction_uses_correct_article(
    make_character: CharacterFactory, species: str, article: str
) -> None:
    assert f"I'm {article}" in introduce(make_character(1, species=species))


def test_unknown_location_and_status_are_phrased_naturally(
    make_character: CharacterFactory,
) -> None:
    character = make_character(1, status="unknown", location={"name": "unknown", "url": ""})

    text = introduce(character)

    assert "an unknown location" in text
    assert "of unknown status" in text


@pytest.mark.parametrize(
    ("comparison", "expected"),
    [
        (LocationComparison.SAME, "SAME location"),
        (LocationComparison.DIFFERENT, "DIFFERENT locations"),
        (LocationComparison.UNDETERMINED, "UNDETERMINED"),
    ],
)
def test_comparison_sentence_states_the_result(
    make_character: CharacterFactory, comparison: LocationComparison, expected: str
) -> None:
    sentence = describe_comparison(make_character(1), make_character(2), comparison)

    assert expected in sentence


def test_report_contains_both_introductions_and_comparison(
    make_character: CharacterFactory,
) -> None:
    first, second = make_character(1, name="Alpha"), make_character(2, name="Beta")

    report = render_report(first, second, LocationComparison.SAME)

    assert "Hi, I'm Alpha" in report
    assert "Hi, I'm Beta" in report
    assert "SAME location" in report


def test_write_report_creates_directory_and_file(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "artifacts"

    path = write_report(target, "hello\n")

    assert path == target / INTRODUCTIONS_FILENAME
    assert path.read_text(encoding="utf-8") == "hello\n"


def test_write_report_wraps_filesystem_errors(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x")

    with pytest.raises(ArtifactError) as excinfo:
        write_report(blocker / "sub", "text")

    assert isinstance(excinfo.value.__cause__, OSError)
