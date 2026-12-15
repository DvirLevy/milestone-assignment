"""Unit tests for the API client with mocked HTTP (AUT-FR-1, 5, 10, 13, 15)."""

from typing import Any

import pytest
import responses
from responses.registries import OrderedRegistry

from briefcam_automation.api.rick_and_morty_client import RickAndMortyClient
from briefcam_automation.exceptions import (
    ApiError,
    NotFoundError,
    ResponseValidationError,
)

from .conftest import BASE_URL, CharacterPayloadFactory, EpisodePayloadFactory


def _page(results: list[dict[str, Any]], next_page: int | None, pages: int = 3) -> dict[str, Any]:
    next_url = f"{BASE_URL}/episode?page={next_page}" if next_page else None
    return {
        "info": {"count": 6, "pages": pages, "next": next_url, "prev": None},
        "results": results,
    }


@responses.activate
def test_all_episodes_are_collected_across_pages_each_fetched_once(
    rm_client: RickAndMortyClient, episode_payload: EpisodePayloadFactory
) -> None:
    for page in (1, 2, 3):
        responses.get(
            f"{BASE_URL}/episode",
            match=[responses.matchers.query_param_matcher({"page": str(page)})],
            json=_page(
                [episode_payload(page * 2 - 1), episode_payload(page * 2)],
                next_page=page + 1 if page < 3 else None,
            ),
        )

    episodes = rm_client.get_all_episodes()

    assert [episode.id for episode in episodes] == [1, 2, 3, 4, 5, 6]
    assert len(responses.calls) == 3


@responses.activate
def test_single_page_result_makes_one_request(
    rm_client: RickAndMortyClient, episode_payload: EpisodePayloadFactory
) -> None:
    responses.get(f"{BASE_URL}/episode", json=_page([episode_payload(1)], None, pages=1))

    assert len(rm_client.get_all_episodes()) == 1
    assert len(responses.calls) == 1


@responses.activate
def test_repeated_next_page_stops_with_error(
    rm_client: RickAndMortyClient, episode_payload: EpisodePayloadFactory
) -> None:
    responses.get(f"{BASE_URL}/episode", json=_page([episode_payload(1)], next_page=1))

    with pytest.raises(ResponseValidationError, match="revisited"):
        rm_client.get_all_episodes()
    assert len(responses.calls) == 1


@responses.activate
@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"results": []}, id="missing-info"),
        pytest.param({"info": {"count": 0, "pages": 0, "next": None}}, id="missing-results"),
        pytest.param([], id="not-an-object"),
        pytest.param(
            {"info": {"count": 1, "pages": 1, "next": None}, "results": [{"id": 1}]},
            id="malformed-episode",
        ),
    ],
)
def test_malformed_episode_page_raises_and_returns_no_partial_list(
    rm_client: RickAndMortyClient, body: Any
) -> None:
    responses.get(f"{BASE_URL}/episode", json=body)

    with pytest.raises(ResponseValidationError):
        rm_client.get_all_episodes()


@responses.activate
def test_non_json_body_raises_validation_error(rm_client: RickAndMortyClient) -> None:
    responses.get(f"{BASE_URL}/episode", body="<html>oops</html>", content_type="text/html")

    with pytest.raises(ResponseValidationError, match="not valid JSON"):
        rm_client.get_all_episodes()


@responses.activate
def test_next_url_without_page_parameter_raises(
    rm_client: RickAndMortyClient, episode_payload: EpisodePayloadFactory
) -> None:
    body = _page([episode_payload(1)], None)
    body["info"]["next"] = f"{BASE_URL}/episode"
    responses.get(f"{BASE_URL}/episode", json=body)

    with pytest.raises(ResponseValidationError, match="'page' parameter"):
        rm_client.get_all_episodes()


@responses.activate
def test_two_characters_are_fetched_with_one_request_in_requested_order(
    rm_client: RickAndMortyClient, character_payload: CharacterPayloadFactory
) -> None:
    responses.get(f"{BASE_URL}/character/5,2", json=[character_payload(2), character_payload(5)])

    characters = rm_client.get_characters([5, 2])

    assert [character.id for character in characters] == [5, 2]
    assert len(responses.calls) == 1


@responses.activate
def test_single_object_response_is_normalized_to_list(
    rm_client: RickAndMortyClient, character_payload: CharacterPayloadFactory
) -> None:
    responses.get(f"{BASE_URL}/character/4", json=character_payload(4))

    characters = rm_client.get_characters([4])

    assert [character.id for character in characters] == [4]


def test_no_ids_makes_no_request(rm_client: RickAndMortyClient) -> None:
    with responses.RequestsMock() as mock:
        assert rm_client.get_characters([]) == []
        assert len(mock.calls) == 0


@responses.activate
def test_response_missing_a_requested_character_raises(
    rm_client: RickAndMortyClient, character_payload: CharacterPayloadFactory
) -> None:
    responses.get(f"{BASE_URL}/character/1,2", json=[character_payload(1), character_payload(3)])

    with pytest.raises(ResponseValidationError, match="Requested character ids"):
        rm_client.get_characters([1, 2])


@responses.activate
def test_invalid_character_in_response_raises_with_cause(
    rm_client: RickAndMortyClient, character_payload: CharacterPayloadFactory
) -> None:
    broken = character_payload(2)
    del broken["name"]
    responses.get(f"{BASE_URL}/character/1,2", json=[character_payload(1), broken])

    with pytest.raises(ResponseValidationError) as excinfo:
        rm_client.get_characters([1, 2])

    assert excinfo.value.__cause__ is not None
    assert "name" in str(excinfo.value)


@responses.activate
def test_get_character_returns_validated_model(
    rm_client: RickAndMortyClient, character_payload: CharacterPayloadFactory
) -> None:
    responses.get(f"{BASE_URL}/character/1", json=character_payload(1, name="Rick Sanchez"))

    assert rm_client.get_character(1).name == "Rick Sanchez"


@responses.activate
def test_missing_character_raises_not_found_without_retry(rm_client: RickAndMortyClient) -> None:
    responses.get(f"{BASE_URL}/character/999999", status=404, json={"error": "Character not found"})

    with pytest.raises(NotFoundError) as excinfo:
        rm_client.get_character(999999)

    assert excinfo.value.status_code == 404
    assert len(responses.calls) == 1


@responses.activate(registry=OrderedRegistry)
def test_transient_failures_are_retried_until_success(
    rm_client: RickAndMortyClient, character_payload: CharacterPayloadFactory
) -> None:
    responses.get(f"{BASE_URL}/character/1", status=503)
    responses.get(f"{BASE_URL}/character/1", status=429)
    responses.get(f"{BASE_URL}/character/1", json=character_payload(1))

    assert rm_client.get_character(1).id == 1
    assert len(responses.calls) == 3


@responses.activate
def test_exhausted_retries_raise_api_error_with_status(rm_client: RickAndMortyClient) -> None:
    responses.get(f"{BASE_URL}/character/1", status=503)

    with pytest.raises(ApiError) as excinfo:
        rm_client.get_character(1)

    assert not isinstance(excinfo.value, NotFoundError)
    assert excinfo.value.status_code == 503
    assert len(responses.calls) == 3  # 1 attempt + 2 retries


@responses.activate
def test_non_retryable_client_error_is_not_retried(rm_client: RickAndMortyClient) -> None:
    responses.get(f"{BASE_URL}/character/1", status=400)

    with pytest.raises(ApiError) as excinfo:
        rm_client.get_character(1)

    assert excinfo.value.status_code == 400
    assert len(responses.calls) == 1
