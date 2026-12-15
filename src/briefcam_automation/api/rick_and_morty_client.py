"""Rick and Morty API client: endpoints, pagination and response validation only."""

import logging
from urllib.parse import parse_qs, urlparse

from briefcam_automation.api.http_client import HttpClient
from briefcam_automation.exceptions import ResponseValidationError
from briefcam_automation.models.character import Character
from briefcam_automation.models.episode import Episode, EpisodePage
from briefcam_automation.validators.response import ensure_status, parse_response

logger = logging.getLogger(__name__)


class RickAndMortyClient:
    """Typed access to the Rick and Morty API. The HTTP client is injected and not owned."""

    def __init__(self, http: HttpClient) -> None:
        self._http = http

    def get_all_episodes(self) -> list[Episode]:
        """Fetch every episode by following ``info.next`` until the last page.

        Raises:
            ResponseValidationError: A page is malformed or pagination does not terminate.
        """
        episodes: list[Episode] = []
        visited: set[int] = set()
        page_number: int | None = 1
        while page_number is not None:
            if page_number in visited:
                raise ResponseValidationError(f"Pagination revisited episode page {page_number}")
            visited.add(page_number)
            page = self._get_episode_page(page_number)
            episodes.extend(page.results)
            page_number = self._next_page_number(page)
        logger.info("Fetched %d episodes across %d pages", len(episodes), len(visited))
        return episodes

    def get_character(self, character_id: int) -> Character:
        """Fetch one character.

        Raises:
            NotFoundError: The character does not exist.
        """
        response = self._http.get(f"character/{character_id}")
        ensure_status(response, 200)
        return parse_response(response, Character)

    def get_characters(self, character_ids: list[int]) -> list[Character]:
        """Fetch several characters with a single request.

        The API returns a bare object for one id and an array for several; both are
        normalized to a list. Characters are returned in the order requested.

        Raises:
            ResponseValidationError: The response does not contain exactly the requested ids.
        """
        if not character_ids:
            return []
        path = "character/" + ",".join(str(character_id) for character_id in character_ids)
        response = self._http.get(path)
        ensure_status(response, 200)
        model = Character if len(character_ids) == 1 else list[Character]
        parsed = parse_response(response, model)
        characters = [parsed] if isinstance(parsed, Character) else parsed

        by_id = {character.id: character for character in characters}
        if len(characters) != len(character_ids) or set(by_id) != set(character_ids):
            raise ResponseValidationError(
                f"Requested character ids {sorted(character_ids)} but received {sorted(by_id)}"
            )
        return [by_id[character_id] for character_id in character_ids]

    def _get_episode_page(self, page_number: int) -> EpisodePage:
        response = self._http.get("episode", params={"page": page_number})
        ensure_status(response, 200)
        return parse_response(response, EpisodePage)

    @staticmethod
    def _next_page_number(page: EpisodePage) -> int | None:
        if page.info.next is None:
            return None
        values = parse_qs(urlparse(str(page.info.next)).query).get("page", [])
        if len(values) != 1 or not values[0].isdecimal():
            raise ResponseValidationError("info.next does not carry a numeric 'page' parameter")
        return int(values[0])
