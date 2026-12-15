"""Redaction of secrets before anything reaches logs, screenshots metadata or reports."""

import re
from collections.abc import Mapping
from typing import Any

REDACTED = "***REDACTED***"
SENSITIVE_KEYS = frozenset(
    {
        "authorization",
        "proxy_authorization",
        "cookie",
        "set_cookie",
        "x_api_key",
        "api_key",
        "apikey",
        "password",
        "passwd",
        "secret",
        "client_secret",
        "token",
        "access_token",
        "refresh_token",
        "id_token",
    }
)

_AUTH_SCHEME_PATTERN = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9\-._~+/]+=*")
_KEY_VALUE_PATTERN = re.compile(
    r"""(?ix)
    (["']?(?:password|passwd|secret|client_secret|token|access_token|refresh_token|id_token
        |api[_-]?key|authorization)["']?\s*[:=]\s*["']?)
    ([^"'\s,&;]+)
    """
)


def is_sensitive_key(key: str) -> bool:
    """Return True when a header/field name usually holds a secret."""
    return key.lower().replace("-", "_") in SENSITIVE_KEYS


def redact_headers(headers: Mapping[str, str]) -> dict[str, str]:
    """Return a copy of headers with sensitive values replaced."""
    return {key: REDACTED if is_sensitive_key(key) else value for key, value in headers.items()}


def redact_data(data: Any) -> Any:
    """Recursively redact sensitive keys in JSON-like data."""
    if isinstance(data, Mapping):
        return {
            key: REDACTED if is_sensitive_key(str(key)) else redact_data(value)
            for key, value in data.items()
        }
    if isinstance(data, list):
        return [redact_data(item) for item in data]
    return data


def redact_text(text: str) -> str:
    """Redact auth schemes and ``key=value`` / ``"key": "value"`` secrets in free text."""
    text = _AUTH_SCHEME_PATTERN.sub(lambda match: f"{match.group(1)} {REDACTED}", text)
    return _KEY_VALUE_PATTERN.sub(lambda match: f"{match.group(1)}{REDACTED}", text)
