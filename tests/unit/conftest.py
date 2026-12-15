"""Fixtures for unit tests: payload/model factories and a mocked-HTTP API client."""

import os
import random
from collections.abc import Callable, Iterator
from typing import Any

import pytest

from briefcam_automation.api.http_client import HttpClient, build_retry
from briefcam_automation.api.rick_and_morty_client import RickAndMortyClient
from briefcam_automation.config import ENV_PREFIX
from briefcam_automation.models.character import Character
from briefcam_automation.models.episode import Episode

BASE_URL = "https://rm.example.test/api"

CharacterPayloadFactory = Callable[..., dict[str, Any]]
CharacterFactory = Callable[..., Character]
EpisodePayloadFactory = Callable[..., dict[str, Any]]
EpisodeFactory = Callable[..., Episode]


@pytest.fixture(autouse=True)
def _clean_automation_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep unit tests hermetic: ignore AUTOMATION_* variables set by the host or container."""
    for name in [name for name in os.environ if name.startswith(ENV_PREFIX)]:
        monkeypatch.delenv(name)


@pytest.fixture
def base_url() -> str:
    """Base URL of the mocked API."""
    return BASE_URL


@pytest.fixture
def character_payload() -> CharacterPayloadFactory:
    """Build a raw API character payload; keyword overrides replace top-level fields."""

    def build(character_id: int = 1, **overrides: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": character_id,
            "name": f"Character {character_id}",
            "status": "Alive",
            "species": "Human",
            "type": "",
            "gender": "Male",
            "origin": {"name": "Earth", "url": "https://rm.example.test/api/location/1"},
            "location": {"name": "Citadel", "url": "https://rm.example.test/api/location/3"},
            "image": f"https://rm.example.test/api/character/avatar/{character_id}.jpeg",
            "episode": [],
            "url": f"{BASE_URL}/character/{character_id}",
            "created": "2017-11-04T18:48:46.250Z",
        }
        payload.update(overrides)
        return payload

    return build


@pytest.fixture
def make_character(character_payload: CharacterPayloadFactory) -> CharacterFactory:
    """Build a validated Character; keyword overrides replace fields."""

    def build(character_id: int = 1, **overrides: Any) -> Character:
        return Character.model_validate(character_payload(character_id, **overrides))

    return build


@pytest.fixture
def episode_payload() -> EpisodePayloadFactory:
    """Build a raw API episode payload with ``character_count`` characters."""

    def build(episode_id: int = 1, character_count: int = 3, **overrides: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": episode_id,
            "name": f"Episode {episode_id}",
            "episode": f"S01E{episode_id:02d}",
            "characters": [f"{BASE_URL}/character/{n}" for n in range(1, character_count + 1)],
        }
        payload.update(overrides)
        return payload

    return build


@pytest.fixture
def make_episode(episode_payload: EpisodePayloadFactory) -> EpisodeFactory:
    """Build a validated Episode."""

    def build(episode_id: int = 1, character_count: int = 3, **overrides: Any) -> Episode:
        return Episode.model_validate(episode_payload(episode_id, character_count, **overrides))

    return build


@pytest.fixture
def seeded_rng() -> random.Random:
    """Fixed-seed generator so unit tests are deterministic."""
    return random.Random(1234)


@pytest.fixture
def rm_client() -> Iterator[RickAndMortyClient]:
    """API client over a real HttpClient (2 retries, no backoff); mock with ``responses``."""
    http = HttpClient(
        BASE_URL,
        connect_timeout=1,
        read_timeout=1,
        retry=build_retry(max_retries=2, backoff_factor=0, backoff_max=0.1),
    )
    try:
        yield RickAndMortyClient(http)
    finally:
        http.close()
