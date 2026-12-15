"""Integration tests against the real Rick and Morty API (AUT-FR-12, 13, 52).

An API outage fails these tests by design: they are part of the gated suite.
"""

import pytest

from briefcam_automation.api.http_client import HttpClient
from briefcam_automation.api.rick_and_morty_client import RickAndMortyClient
from briefcam_automation.exceptions import NotFoundError
from briefcam_automation.models.character import Character
from briefcam_automation.utils.steps import step, verify

KNOWN_CHARACTER_ID = 1
KNOWN_CHARACTER_NAME = "Rick Sanchez"
MISSING_CHARACTER_ID = 999_999
EXPECTED_STATUSES = {"Alive", "Dead", "unknown"}


@pytest.fixture
def client(http_client: HttpClient) -> RickAndMortyClient:
    """API client over the shared session-scoped HTTP client."""
    return RickAndMortyClient(http_client)


@pytest.mark.sanity
def test_known_character_has_all_required_attributes(client: RickAndMortyClient) -> None:
    """A known character (Rick Sanchez) comes back with all of their details."""
    with step(f"Ask the service for character number {KNOWN_CHARACTER_ID}"):
        character = client.get_character(KNOWN_CHARACTER_ID)

    with step("Check that a character was returned with the right identity"):
        verify("The answer is a character record", isinstance(character, Character))
        verify("The character number is 1", character.id == KNOWN_CHARACTER_ID, actual=character.id)
        verify(
            f"The name is {KNOWN_CHARACTER_NAME}",
            character.name == KNOWN_CHARACTER_NAME,
            actual=character.name,
        )

    with step("Check the character's personal details"):
        verify(
            "The status is Alive, Dead or unknown",
            character.status in EXPECTED_STATUSES,
            actual=character.status,
        )
        verify("The species is Human", character.species == "Human", actual=character.species)
        verify(
            "A location name is present",
            bool(character.location.name),
            actual=character.location.name,
        )
        verify(
            "The location link is a secure (https) address, or empty",
            character.location.url.startswith("https://") or character.location.url == "",
            actual=character.location.url or "(empty)",
        )

    with step("Check the character's picture address"):
        image = str(character.image)
        verify("The picture address is secure (https)", image.startswith("https://"), actual=image)
        verify(
            "The picture is a .jpeg, .jpg or .png file",
            image.endswith((".jpeg", ".jpg", ".png")),
            actual=image,
        )


@pytest.mark.negative
def test_nonexistent_character_raises_not_found_with_404(client: RickAndMortyClient) -> None:
    """Asking for a character that does not exist is rejected with "not found" (404)."""
    missing = f"Ask the service for character number {MISSING_CHARACTER_ID}, which does not exist"
    with step(missing), pytest.raises(NotFoundError) as excinfo:
        client.get_character(MISSING_CHARACTER_ID)

    with step("Check how the service refused"):
        verify(
            "The refusal is the standard 'not found' status 404",
            excinfo.value.status_code == 404,
            actual=excinfo.value.status_code,
        )
        verify(
            "The refusal names the number that was asked for",
            str(MISSING_CHARACTER_ID) in excinfo.value.url,
            actual=excinfo.value.url,
        )


@pytest.mark.functional
def test_two_characters_are_returned_by_a_single_request(client: RickAndMortyClient) -> None:
    """Two characters can be fetched together, in the order they were requested."""
    with step("Ask the service for characters number 2 and 1 in one request"):
        characters = client.get_characters([2, 1])

    with step("Check the answer"):
        ids = [character.id for character in characters]
        verify("Characters come back in the requested order: 2 then 1", ids == [2, 1], actual=ids)
        verify(
            "The two characters are different people",
            len({character.id for character in characters}) == 2,
        )


@pytest.mark.functional
def test_all_episodes_cover_every_page(client: RickAndMortyClient) -> None:
    """The full episode list is collected across all pages, without gaps or duplicates."""
    with step("Ask the service for the complete list of episodes (it arrives in several pages)"):
        episodes = client.get_all_episodes()

    with step("Check the list is complete and clean"):
        verify(
            "There are more than 20 episodes, so more than one page was read",
            len(episodes) > 20,  # more than one page of 20
            actual=len(episodes),
        )
        verify(
            "No episode appears twice",
            len({episode.id for episode in episodes}) == len(episodes),
        )
        verify("Every episode lists at least one character", all(e.character_ids for e in episodes))
