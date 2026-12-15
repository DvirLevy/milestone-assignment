"""Single entry point for HTTP communication: pooled session, timeouts, bounded retries."""

import logging
from collections.abc import Mapping
from types import TracebackType
from typing import Any, Self

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from briefcam_automation.config import Settings
from briefcam_automation.exceptions import ApiError
from briefcam_automation.utils.sanitize import redact_text

logger = logging.getLogger(__name__)

TRANSIENT_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
IDEMPOTENT_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "PUT", "DELETE"})


def build_retry(max_retries: int, backoff_factor: float, backoff_max: float) -> Retry:
    """Build a bounded retry policy for transient failures.

    Only idempotent methods are retried; 4xx client errors other than 429 are never retried.
    ``Retry-After`` is honored.
    """
    return Retry(
        total=max_retries,
        connect=max_retries,
        read=max_retries,
        status=max_retries,
        other=0,
        backoff_factor=backoff_factor,
        backoff_max=backoff_max,
        status_forcelist=TRANSIENT_STATUS_CODES,
        allowed_methods=IDEMPOTENT_METHODS,
        respect_retry_after_header=True,
        raise_on_status=False,
    )


class HttpClient:
    """Thin transport wrapper over ``requests.Session``.

    Returns the response for any HTTP status: deciding what is expected belongs to API
    clients. Raises ``ApiError`` only for network-level failures (after bounded retries).
    """

    def __init__(
        self,
        base_url: str,
        *,
        connect_timeout: float,
        read_timeout: float,
        retry: Retry,
        default_headers: Mapping[str, str] | None = None,
        session: requests.Session | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = (connect_timeout, read_timeout)
        self._session = session or requests.Session()
        adapter = HTTPAdapter(max_retries=retry)
        self._session.mount("https://", adapter)
        self._session.mount("http://", adapter)
        if default_headers:
            self._session.headers.update(default_headers)

    @classmethod
    def from_settings(cls, settings: Settings) -> Self:
        """Create a client configured from settings."""
        return cls(
            str(settings.api_base_url),
            connect_timeout=settings.http_connect_timeout,
            read_timeout=settings.http_read_timeout,
            retry=build_retry(
                settings.http_max_retries,
                settings.http_backoff_factor,
                settings.http_backoff_max,
            ),
            default_headers={"Accept": "application/json"},
        )

    def request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> requests.Response:
        """Send a request relative to the base URL."""
        method = method.upper()
        url = f"{self._base_url}/{path.lstrip('/')}"
        safe_url = redact_text(url)
        logger.debug("HTTP %s %s", method, safe_url)
        try:
            response = self._session.request(
                method, url, params=params, headers=headers, timeout=self._timeout
            )
        except requests.RequestException as exc:
            logger.error("HTTP %s %s failed: %s", method, safe_url, type(exc).__name__)
            raise ApiError(
                f"{method} {safe_url} failed: {type(exc).__name__}", method=method, url=safe_url
            ) from exc

        logger.info(
            "HTTP %s %s -> %s (%.0f ms)",
            method,
            redact_text(response.url),
            response.status_code,
            response.elapsed.total_seconds() * 1000,
        )
        return response

    def get(self, path: str, **kwargs: Any) -> requests.Response:
        """Send a GET request."""
        return self.request("GET", path, **kwargs)

    def close(self) -> None:
        """Release pooled connections."""
        self._session.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()
