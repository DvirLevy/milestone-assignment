"""Unit tests for secret redaction."""

import pytest

from briefcam_automation.utils.sanitize import REDACTED, redact_data, redact_headers, redact_text


def test_redacts_sensitive_headers_only() -> None:
    headers = {"Authorization": "Bearer abc", "X-Api-Key": "k", "Accept": "application/json"}

    assert redact_headers(headers) == {
        "Authorization": REDACTED,
        "X-Api-Key": REDACTED,
        "Accept": "application/json",
    }


def test_redacts_nested_data() -> None:
    data = {"user": {"name": "a", "password": "p"}, "items": [{"token": "t"}]}

    assert redact_data(data) == {
        "user": {"name": "a", "password": REDACTED},
        "items": [{"token": REDACTED}],
    }


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        ("Authorization: Bearer eyJhbGciOi.payload.sig", "eyJhbGciOi"),
        ("https://x.test/items?api_key=abc123&page=2", "abc123"),
        ('{"password": "hunter2"}', "hunter2"),
    ],
)
def test_redacts_secrets_in_text(text: str, secret: str) -> None:
    redacted = redact_text(text)

    assert secret not in redacted
    assert REDACTED in redacted
