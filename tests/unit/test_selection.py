"""Unit tests for pure selection logic (AUT-FR-2..4, AUT-FR-16)."""

import random

import pytest

from briefcam_automation.exceptions import NoEligibleEpisodeError, SelectionError
from briefcam_automation.services.selection import (
    filter_eligible_episodes,
    select_character_ids,
    select_episode,
)

from .conftest import BASE_URL, EpisodeFactory

MIN_CHARACTERS = 30


def test_filter_uses_inclusive_threshold(make_episode: EpisodeFactory) -> None:
    episodes = [make_episode(n, count) for n, count in ((1, 29), (2, 30), (3, 31))]

    eligible = filter_eligible_episodes(episodes, MIN_CHARACTERS)

    assert [episode.id for episode in eligible] == [2, 3]


def test_filter_counts_distinct_characters_only(make_episode: EpisodeFactory) -> None:
    duplicated = [f"{BASE_URL}/character/{n % 10 + 1}" for n in range(1, 41)]
    episode = make_episode(1, characters=duplicated)

    assert filter_eligible_episodes([episode], MIN_CHARACTERS) == []


def test_filter_respects_configured_minimum(make_episode: EpisodeFactory) -> None:
    episodes = [make_episode(1, 5), make_episode(2, 10)]

    assert [e.id for e in filter_eligible_episodes(episodes, 10)] == [2]


def test_no_eligible_episode_raises(
    make_episode: EpisodeFactory, seeded_rng: random.Random
) -> None:
    with pytest.raises(NoEligibleEpisodeError, match="at least 30"):
        select_episode([make_episode(1, 29)], MIN_CHARACTERS, seeded_rng)


def test_empty_episode_list_raises(seeded_rng: random.Random) -> None:
    with pytest.raises(NoEligibleEpisodeError):
        select_episode([], MIN_CHARACTERS, seeded_rng)


def test_selected_episode_is_always_eligible(make_episode: EpisodeFactory) -> None:
    episodes = [make_episode(n, 5 if n % 2 else 40) for n in range(1, 21)]

    for seed in range(25):
        chosen = select_episode(episodes, MIN_CHARACTERS, random.Random(seed))
        assert len(chosen.character_ids) >= MIN_CHARACTERS


def test_same_seed_selects_same_episode(make_episode: EpisodeFactory) -> None:
    episodes = [make_episode(n, 40) for n in range(1, 21)]

    first = select_episode(episodes, MIN_CHARACTERS, random.Random(7))
    second = select_episode(episodes, MIN_CHARACTERS, random.Random(7))

    assert first == second


def test_selected_character_ids_are_distinct_and_belong_to_episode(
    make_episode: EpisodeFactory,
) -> None:
    episode = make_episode(1, 5)

    for seed in range(50):
        first, second = select_character_ids(episode, random.Random(seed))
        assert first != second
        assert {first, second} <= set(episode.character_ids)


def test_duplicate_urls_never_yield_same_character_twice(make_episode: EpisodeFactory) -> None:
    urls = [f"{BASE_URL}/character/1", f"{BASE_URL}/character/1", f"{BASE_URL}/character/2"]
    episode = make_episode(1, characters=urls)

    for seed in range(50):
        assert len(set(select_character_ids(episode, random.Random(seed)))) == 2


def test_same_seed_selects_same_characters(make_episode: EpisodeFactory) -> None:
    episode = make_episode(1, 40)

    assert select_character_ids(episode, random.Random(3)) == select_character_ids(
        episode, random.Random(3)
    )


@pytest.mark.parametrize("urls", [[], [f"{BASE_URL}/character/1"], [f"{BASE_URL}/character/1"] * 3])
def test_fewer_than_two_distinct_characters_raises(
    make_episode: EpisodeFactory, seeded_rng: random.Random, urls: list[str]
) -> None:
    with pytest.raises(SelectionError, match="need 2"):
        select_character_ids(make_episode(1, characters=urls), seeded_rng)
