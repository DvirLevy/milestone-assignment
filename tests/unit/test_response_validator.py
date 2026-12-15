"""Unit tests for response status checks and model validation."""

import pytest
import requests
import responses
from pydantic import BaseModel

from briefcam_automation.exceptions import ApiError, NotFoundError, ResponseValidationError
from briefcam_automation.validators.response import ensure_status, parse_response

URL = "https://api.example.test/thing"


class Thing(BaseModel):
    id: int
    name: str


@responses.activate
def test_ensure_status_accepts_expected_code() -> None:
    responses.get(URL, json={}, status=200)

    ensure_status(requests.get(URL, timeout=1), 200)


@responses.activate
def test_not_found_raises_not_found_error_with_status() -> None:
    responses.get(URL, json={"error": "nope"}, status=404)

    with pytest.raises(NotFoundError) as error:
        ensure_status(requests.get(URL, timeout=1), 200)

    assert error.value.status_code == 404
    assert isinstance(error.value, ApiError)


@responses.activate
def test_other_unexpected_status_raises_api_error() -> None:
    responses.get(URL, status=500)

    with pytest.raises(ApiError) as error:
        ensure_status(requests.get(URL, timeout=1), 200)

    assert error.value.status_code == 500
    assert not isinstance(error.value, NotFoundError)


@responses.activate
def test_parse_response_returns_validated_model() -> None:
    responses.get(URL, json={"id": 1, "name": "x"})

    assert parse_response(requests.get(URL, timeout=1), Thing) == Thing(id=1, name="x")


@responses.activate
@pytest.mark.parametrize("body", [{"id": 1}, {"id": "abc", "name": "x"}, []])
def test_parse_response_rejects_invalid_payload_with_cause(body: object) -> None:
    responses.get(URL, json=body)

    with pytest.raises(ResponseValidationError) as error:
        parse_response(requests.get(URL, timeout=1), Thing)

    assert error.value.__cause__ is not None


@responses.activate
def test_parse_response_rejects_non_json_body() -> None:
    responses.get(URL, body="<html>", content_type="text/html")

    with pytest.raises(ResponseValidationError, match="not valid JSON"):
        parse_response(requests.get(URL, timeout=1), Thing)
