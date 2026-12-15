"""Expiration arithmetic for temporary environments.

Metadata contract (shared with ``terraform/``):
    creation_time  ISO-8601 with a UTC designator (``Z``) or an explicit offset, e.g.
                   ``2026-12-15T10:30:00Z``. Naive timestamps are rejected.
    ttl            whole hours as an integer or a string of ASCII digits, 1..MAX_TTL_HOURS.

    expiration_time = creation_time + ttl hours; a resource is expired when
    expiration_time <= now.
"""

import re
from datetime import UTC, datetime, timedelta

MAX_TTL_HOURS = 24 * 365
_DIGITS = re.compile(r"[0-9]+")


class InvalidMetadataError(ValueError):
    """A metadata value does not follow the contract."""


def parse_creation_time(value: object) -> datetime:
    """Parse ``creation_time`` into a timezone-aware UTC datetime.

    Raises:
        InvalidMetadataError: Not a string, not ISO-8601, or without a UTC designator/offset.
    """
    if not isinstance(value, str):
        raise InvalidMetadataError("creation_time must be a string")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise InvalidMetadataError(f"creation_time is not ISO-8601: {value!r}") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise InvalidMetadataError(f"creation_time has no UTC designator or offset: {value!r}")
    return parsed.astimezone(UTC)


def parse_ttl_hours(value: object) -> int:
    """Parse ``ttl`` (whole hours).

    Raises:
        InvalidMetadataError: Not a positive whole number, or above ``MAX_TTL_HOURS``.
    """
    if isinstance(value, bool):
        raise InvalidMetadataError("ttl must be a whole number of hours")
    if isinstance(value, int):
        hours = value
    elif isinstance(value, str) and _DIGITS.fullmatch(value):
        hours = int(value)
    else:
        raise InvalidMetadataError(f"ttl must be a whole number of hours, got {value!r}")
    if hours < 1:
        raise InvalidMetadataError(f"ttl must be at least 1 hour, got {hours}")
    if hours > MAX_TTL_HOURS:
        raise InvalidMetadataError(f"ttl of {hours} hours exceeds the supported {MAX_TTL_HOURS}")
    return hours


def expiration_time(creation_time: datetime, ttl_hours: int) -> datetime:
    """Return ``creation_time + ttl_hours`` (both already validated)."""
    return creation_time + timedelta(hours=ttl_hours)


def is_expired(expires_at: datetime, now: datetime) -> bool:
    """A resource is expired once ``now`` reaches its expiration time."""
    return expires_at <= now
