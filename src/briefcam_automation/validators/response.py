"""Response status checks and model validation used by API clients."""

from collections.abc import Collection
from http import HTTPStatus

import requests
from pydantic import TypeAdapter, ValidationError

from briefcam_automation.exceptions import (
    ApiError,
    NotFoundError,
    ResponseValidationError,
    format_validation_error,
)
from briefcam_automation.utils.sanitize import redact_text


def ensure_status(response: requests.Response, expected: int | Collection[int]) -> None:
    """Raise ``ApiError`` unless the response status is one of the expected codes."""
    allowed = {expected} if isinstance(expected, int) else set(expected)
    if response.status_code in allowed:
        return
    method = response.request.method or ""
    url = redact_text(response.url)
    if response.status_code == HTTPStatus.NOT_FOUND:
        raise NotFoundError(f"{method} {url} returned 404", method=method, url=url)
    raise ApiError(
        f"{method} {url} returned {response.status_code}, expected {sorted(allowed)}",
        method=method,
        url=url,
        status_code=response.status_code,
    )


def parse_response[T](response: requests.Response, model: type[T]) -> T:
    """Parse the JSON body and validate it against ``model`` (a Pydantic model or type)."""
    url = redact_text(response.url)
    try:
        payload = response.json()
    except requests.JSONDecodeError as exc:
        raise ResponseValidationError(f"Response from {url} is not valid JSON") from exc

    try:
        return TypeAdapter(model).validate_python(payload)
    except ValidationError as exc:
        raise ResponseValidationError(
            f"Response from {url} does not match {getattr(model, '__name__', model)}:\n"
            f"{format_validation_error(exc)}"
        ) from exc
