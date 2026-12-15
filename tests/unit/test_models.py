"""Unit tests for Character and Episode validation."""

from typing import Any

import pytest
from pydantic import ValidationError

from briefcam_automation.models.character import Character
from briefcam_automation.models.episode import Episode, character_id_from_url

from .conftest import BASE_URL, CharacterPayloadFactory, EpisodePayloadFactory


def test_valid_character_payload_is_parsed(character_payload: CharacterPayloadFactory) -> None:
    character = Character.model_validate(character_payload(7, name="Morty Smith"))

    assert (character.id, character.name) == (7, "Morty Smith")
    assert str(character.image).endswith("/7.jpeg")
    assert character.location.name == "Citadel"


def test_unknown_api_fields_are_ignored(character_payload: CharacterPayloadFactory) -> None:
    payload = character_payload(1, brand_new_field="x")

    assert Character.model_validate(payload).id == 1


@pytest.mark.parametrize("missing", ["id", "name", "status", "species", "location", "image"])
def test_missing_required_field_is_rejected(
    character_payload: CharacterPayloadFactory, missing: str
) -> None:
    payload = character_payload(1)
    del payload[missing]

    with pytest.raises(ValidationError, match=missing):
        Character.model_validate(payload)


@pytest.mark.parametrize(
    ("field", "value"),
    [("id", 0), ("id", -3), ("id", "abc"), ("name", ""), ("image", "not-a-url")],
)
def test_invalid_field_value_is_rejected(
    character_payload: CharacterPayloadFactory, field: str, value: Any
) -> None:
    with pytest.raises(ValidationError):
        Character.model_validate(character_payload(1, **{field: value}))


def test_episode_character_ids_are_distinct_and_ordered(
    episode_payload: EpisodePayloadFactory,
) -> None:
    urls = [f"{BASE_URL}/character/{n}" for n in (5, 2, 5, 9, 2)]

    episode = Episode.model_validate(episode_payload(characters=urls))

    assert episode.character_ids == [5, 2, 9]


@pytest.mark.parametrize(
    "bad_url", [f"{BASE_URL}/character/abc", f"{BASE_URL}/character/0", f"{BASE_URL}/character/"]
)
def test_episode_with_unparsable_character_url_is_rejected(
    episode_payload: EpisodePayloadFactory, bad_url: str
) -> None:
    with pytest.raises(ValidationError):
        Episode.model_validate(episode_payload(characters=[bad_url]))


def test_character_id_from_url_accepts_trailing_slash() -> None:
    assert character_id_from_url(f"{BASE_URL}/character/42/") == 42
