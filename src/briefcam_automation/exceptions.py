"""Framework exception hierarchy.

Every exception carries application-level context; always raise with ``from exc`` so the
original cause is preserved.
"""

from http import HTTPStatus

from pydantic import ValidationError


class AutomationError(Exception):
    """Base class for all framework errors."""


class ConfigurationError(AutomationError):
    """Configuration is missing or invalid."""


class ApiError(AutomationError):
    """An HTTP call failed at the network level or returned an unexpected status."""

    def __init__(
        self,
        message: str,
        *,
        method: str,
        url: str,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.method = method
        self.url = url
        self.status_code = status_code


class NotFoundError(ApiError):
    """The requested resource does not exist (HTTP 404)."""

    def __init__(self, message: str, *, method: str, url: str) -> None:
        super().__init__(message, method=method, url=url, status_code=HTTPStatus.NOT_FOUND)


class ResponseValidationError(AutomationError):
    """A response body could not be parsed or does not match its expected model."""


class SelectionError(AutomationError):
    """Random selection is impossible for the given data."""


class NoEligibleEpisodeError(SelectionError):
    """No episode has enough characters."""


class BrowserError(AutomationError):
    """The browser could not be started or configured."""


class ArtifactError(AutomationError):
    """An artifact (screenshot, report file) could not be written."""


def format_validation_error(exc: ValidationError) -> str:
    """Format a Pydantic error without echoing input values, which may contain secrets."""
    lines = []
    for error in exc.errors(include_input=False, include_url=False):
        location = ".".join(str(part) for part in error["loc"]) or "<root>"
        lines.append(f"  - {location}: {error['msg']}")
    return "\n".join(lines)
