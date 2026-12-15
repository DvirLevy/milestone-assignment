"""Orchestrates the Task 1 flow: fetch, select, retrieve, compare."""

import logging
import random
from dataclasses import dataclass

from briefcam_automation.api.rick_and_morty_client import RickAndMortyClient
from briefcam_automation.models.character import Character, LocationComparison
from briefcam_automation.models.episode import Episode
from briefcam_automation.services.location import compare_locations
from briefcam_automation.services.selection import select_character_ids, select_episode

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CharacterPair:
    """Two selected characters, where they were picked from, and their location comparison."""

    episode: Episode
    first: Character
    second: Character
    comparison: LocationComparison


class CharacterService:
    """Business flow over an injected API client and random generator."""

    def __init__(
        self, client: RickAndMortyClient, rng: random.Random, min_episode_characters: int
    ) -> None:
        self._client = client
        self._rng = rng
        self._min_episode_characters = min_episode_characters

    def pick_character_pair(self) -> CharacterPair:
        """Select an eligible episode and two distinct characters, then compare locations."""
        episodes = self._client.get_all_episodes()
        episode = select_episode(episodes, self._min_episode_characters, self._rng)
        first_id, second_id = select_character_ids(episode, self._rng)
        first, second = self._client.get_characters([first_id, second_id])
        comparison = compare_locations(first, second)
        logger.info(
            "Location comparison for '%s' and '%s': %s",
            first.name,
            second.name,
            comparison.value,
        )
        return CharacterPair(episode, first, second, comparison)
