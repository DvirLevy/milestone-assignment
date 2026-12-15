"""Integration tests against the real Rick and Morty API (AUT-FR-12, 13, 52).

An API outage fails these tests by design: they are part of the gated suite.
"""

import pytest

from briefcam_automation.api.http_client import HttpClient
from briefcam_automation.api.rick_and_morty_client import RickAndMortyClient
from briefcam_automation.exceptions import NotFoundError
from briefcam_automation.models.character import Character

KNOWN_CHARACTER_ID = 1
KNOWN_CHARACTER_NAME = "Rick Sanchez"
MISSING_CHARACTER_ID = 999_999
EXPECTED_STATUSES = {"Alive", "Dead", "unknown"}


@pytest.fixture
def client(http_client: HttpClient) -> RickAndMortyClient:
    """API client over the shared session-scoped HTTP client."""
    return RickAndMortyClient(http_client)


def test_known_character_has_all_required_attributes(client: RickAndMortyClient) -> None:
    character = client.get_character(KNOWN_CHARACTER_ID)

    assert isinstance(character, Character)
    assert character.id == KNOWN_CHARACTER_ID
    assert character.name == KNOWN_CHARACTER_NAME
    assert character.status in EXPECTED_STATUSES
    assert character.species == "Human"
    assert character.location.name
    assert character.location.url.startswith("https://") or character.location.url == ""
    assert str(character.image).startswith("https://")
    assert str(character.image).endswith((".jpeg", ".jpg", ".png"))


def test_nonexistent_character_raises_not_found_with_404(client: RickAndMortyClient) -> None:
    with pytest.raises(NotFoundError) as excinfo:
        client.get_character(MISSING_CHARACTER_ID)

    assert excinfo.value.status_code == 404
    assert str(MISSING_CHARACTER_ID) in excinfo.value.url


def test_two_characters_are_returned_by_a_single_request(client: RickAndMortyClient) -> None:
    characters = client.get_characters([2, 1])

    assert [character.id for character in characters] == [2, 1]
    assert len({character.id for character in characters}) == 2


def test_all_episodes_cover_every_page(client: RickAndMortyClient) -> None:
    episodes = client.get_all_episodes()

    assert len(episodes) > 20  # more than one page of 20
    assert len({episode.id for episode in episodes}) == len(episodes)
    assert all(episode.character_ids for episode in episodes)
