"""Unit tests for expiration arithmetic (AUT-FR-42)."""

from datetime import UTC, datetime, timedelta, timezone

import pytest
from tools.cleanup.expiration import (
    MAX_TTL_HOURS,
    InvalidMetadataError,
    expiration_time,
    is_expired,
    parse_creation_time,
    parse_ttl_hours,
)

CREATED = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)


def test_expiration_is_creation_plus_ttl_hours() -> None:
    assert expiration_time(CREATED, 24) == datetime(2026, 1, 2, tzinfo=UTC)


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        pytest.param(datetime(2026, 1, 2, 0, 0, 1, tzinfo=UTC), True, id="one-second-after"),
        pytest.param(datetime(2026, 1, 1, 23, 59, 59, tzinfo=UTC), False, id="one-second-before"),
        pytest.param(datetime(2026, 1, 2, 0, 0, 0, tzinfo=UTC), True, id="exactly-at-expiry"),
    ],
)
def test_expiry_boundary(now: datetime, expected: bool) -> None:
    assert is_expired(expiration_time(CREATED, 24), now) is expected


def test_expiry_is_compared_in_absolute_time_across_offsets() -> None:
    created = parse_creation_time("2026-01-01T02:00:00+02:00")  # == 00:00Z
    now = datetime(
        2026, 1, 1, 23, 59, 59, tzinfo=timezone(timedelta(hours=-5))
    )  # == 04:59Z next day

    assert created == CREATED
    assert is_expired(expiration_time(created, 24), now)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2026-12-15T10:30:00Z", datetime(2026, 12, 15, 10, 30, tzinfo=UTC)),
        ("2026-12-15T10:30:00+00:00", datetime(2026, 12, 15, 10, 30, tzinfo=UTC)),
        ("2026-12-15T12:30:00+02:00", datetime(2026, 12, 15, 10, 30, tzinfo=UTC)),
        ("2026-12-15T10:30:00.250Z", datetime(2026, 12, 15, 10, 30, 0, 250000, tzinfo=UTC)),
    ],
)
def test_valid_creation_times_are_normalized_to_utc(value: str, expected: datetime) -> None:
    parsed = parse_creation_time(value)

    assert parsed == expected
    assert parsed.utcoffset() == timedelta(0)


@pytest.mark.parametrize(
    "value",
    ["2026-12-15T10:30:00", "2026-12-15", "yesterday", "", "15/12/2026 10:30", None, 1765794600],
)
def test_invalid_creation_times_are_rejected(value: object) -> None:
    with pytest.raises(InvalidMetadataError):
        parse_creation_time(value)


@pytest.mark.parametrize(
    ("value", "expected"),
    [("24", 24), (24, 24), ("1", 1), ("007", 7), (str(MAX_TTL_HOURS), MAX_TTL_HOURS)],
)
def test_valid_ttl_values(value: object, expected: int) -> None:
    assert parse_ttl_hours(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "abc",
        "",
        " 24",
        "24 ",
        "1.5",
        1.5,
        "-1",
        -1,
        "0",
        0,
        True,
        None,
        "٢٤",
        "24h",
        [24],
        str(MAX_TTL_HOURS + 1),
        10**12,
    ],
)
def test_invalid_ttl_values_are_rejected(value: object) -> None:
    with pytest.raises(InvalidMetadataError):
        parse_ttl_hours(value)
