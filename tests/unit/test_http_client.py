"""Unit tests for the HTTP client (mocked transport, no network)."""

import pytest
import requests
import responses
from responses.registries import OrderedRegistry

from briefcam_automation.api.http_client import HttpClient, build_retry
from briefcam_automation.exceptions import ApiError

BASE_URL = "https://api.example.test"


def make_client(**kwargs: object) -> HttpClient:
    return HttpClient(
        BASE_URL,
        connect_timeout=1,
        read_timeout=1,
        retry=build_retry(max_retries=2, backoff_factor=0, backoff_max=0.1),
        **kwargs,
    )


@responses.activate
def test_sends_default_headers_to_joined_url() -> None:
    responses.get(f"{BASE_URL}/items", json=[], status=200)

    with make_client(default_headers={"Accept": "application/json"}) as client:
        response = client.get("items")

    assert response.status_code == 200
    assert responses.calls[0].request.headers["Accept"] == "application/json"


@responses.activate(registry=OrderedRegistry)
def test_retries_transient_status_for_idempotent_method() -> None:
    responses.get(f"{BASE_URL}/items", status=503)
    responses.get(f"{BASE_URL}/items", json=[], status=200)

    with make_client() as client:
        response = client.get("/items")

    assert response.status_code == 200
    assert len(responses.calls) == 2


@responses.activate(registry=OrderedRegistry)
def test_does_not_retry_client_error() -> None:
    responses.get(f"{BASE_URL}/items/1", status=404)

    with make_client() as client:
        response = client.get("/items/1")

    assert response.status_code == 404
    assert len(responses.calls) == 1


@responses.activate
def test_network_error_is_wrapped_with_cause() -> None:
    responses.get(f"{BASE_URL}/items", body=requests.ConnectionError("refused"))

    with make_client() as client, pytest.raises(ApiError) as error:
        client.get("/items")

    assert isinstance(error.value.__cause__, requests.ConnectionError)


@responses.activate(registry=OrderedRegistry)
def test_retries_internal_server_error() -> None:
    responses.get(f"{BASE_URL}/items", status=500)
    responses.get(f"{BASE_URL}/items", json=[], status=200)

    with make_client() as client:
        response = client.get("/items")

    assert response.status_code == 200
    assert len(responses.calls) == 2


@responses.activate
def test_returns_last_transient_response_when_retries_are_exhausted() -> None:
    responses.get(f"{BASE_URL}/items", status=503)

    with make_client() as client:
        response = client.get("/items")

    assert response.status_code == 503
    assert len(responses.calls) == 3


def test_closes_session_when_context_exits_with_error() -> None:
    session = requests.Session()
    closed: list[bool] = []
    session.close = lambda: closed.append(True)  # type: ignore[method-assign]

    with pytest.raises(RuntimeError), make_client(session=session):
        raise RuntimeError("boom")

    assert closed == [True]
