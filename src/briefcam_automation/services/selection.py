"""Pure random-selection logic: no HTTP, randomness is injected for determinism."""

import logging
import random
from collections.abc import Sequence

from briefcam_automation.exceptions import NoEligibleEpisodeError, SelectionError
from briefcam_automation.models.episode import Episode

logger = logging.getLogger(__name__)

CHARACTERS_PER_PAIR = 2


def filter_eligible_episodes(episodes: Sequence[Episode], min_characters: int) -> list[Episode]:
    """Return episodes featuring at least ``min_characters`` distinct characters."""
    return [episode for episode in episodes if len(episode.character_ids) >= min_characters]


def select_episode(episodes: Sequence[Episode], min_characters: int, rng: random.Random) -> Episode:
    """Pick one eligible episode at random.

    Raises:
        NoEligibleEpisodeError: No episode has enough characters.
    """
    eligible = filter_eligible_episodes(episodes, min_characters)
    if not eligible:
        raise NoEligibleEpisodeError(
            f"None of {len(episodes)} episodes has at least {min_characters} characters"
        )
    chosen = rng.choice(eligible)
    logger.info(
        "Selected episode %s '%s' (%d of %d episodes are eligible)",
        chosen.episode,
        chosen.name,
        len(eligible),
        len(episodes),
    )
    return chosen


def select_character_ids(episode: Episode, rng: random.Random) -> tuple[int, int]:
    """Pick two distinct character ids from an episode.

    Raises:
        SelectionError: The episode has fewer than two distinct characters.
    """
    ids = episode.character_ids
    if len(ids) < CHARACTERS_PER_PAIR:
        raise SelectionError(
            f"Episode {episode.episode} has {len(ids)} distinct character(s); need 2"
        )
    first, second = rng.sample(ids, CHARACTERS_PER_PAIR)
    logger.info("Selected character ids %d and %d", first, second)
    return first, second
