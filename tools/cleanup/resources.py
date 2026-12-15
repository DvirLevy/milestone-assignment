"""Classify raw resource records: out of scope, skipped (invalid), active or expired.

Safety order, most conservative first:
    1. Structurally unusable records are skipped.
    2. Anything that is not provably this automation's (purpose tag and name prefix) is out
       of scope and is never validated, reported as a problem, or touched.
    3. In-scope records with invalid metadata are skipped with a reason.
    4. Only valid, in-scope, past-expiry records become cleanup candidates.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from tools.cleanup.expiration import (
    InvalidMetadataError,
    expiration_time,
    is_expired,
    parse_creation_time,
    parse_ttl_hours,
)

REQUIRED_TAGS = ("owner", "purpose", "creation_time", "ttl", "pipeline_run_id")


class Status(StrEnum):
    """Classification of one resource."""

    OUT_OF_SCOPE = "out_of_scope"
    SKIPPED = "skipped"
    ACTIVE = "active"
    EXPIRED = "expired"


@dataclass(frozen=True)
class Classified:
    """One resource with its classification."""

    ref: str
    name: str | None
    status: Status
    reason: str | None = None
    owner: str | None = None
    pipeline_run_id: str | None = None
    expires_at: datetime | None = None
    locked: bool = False


def classify_resources(
    records: Iterable[Any], *, purpose: str, name_prefix: str, now: datetime
) -> list[Classified]:
    """Classify every record, in input order."""
    return [
        classify_resource(record, index, purpose=purpose, name_prefix=name_prefix, now=now)
        for index, record in enumerate(records)
    ]


def classify_resource(
    record: Any, index: int, *, purpose: str, name_prefix: str, now: datetime
) -> Classified:
    """Classify one record. ``index`` identifies records that have no usable id."""
    fallback_ref = f"#{index}"
    if not isinstance(record, Mapping):
        return _skipped(fallback_ref, None, "record is not a JSON object")

    resource_id = record.get("id")
    name = record.get("name")
    tags = record.get("tags")
    ref = resource_id if _is_text(resource_id) else fallback_ref
    problems = [
        label
        for label, ok in (
            ("id", _is_text(resource_id)),
            ("name", _is_text(name)),
            ("tags", isinstance(tags, Mapping)),
        )
        if not ok
    ]
    if problems:
        return _skipped(
            ref, name if _is_text(name) else None, f"missing or invalid {', '.join(problems)}"
        )
    assert isinstance(tags, Mapping)  # narrowed by the checks above

    if tags.get("purpose") != purpose or not name.startswith(name_prefix):
        return Classified(ref, name, Status.OUT_OF_SCOPE, "purpose or name prefix does not match")

    missing = [tag for tag in REQUIRED_TAGS if not _is_present(tags.get(tag))]
    if missing:
        return _skipped(ref, name, f"missing tag(s): {', '.join(missing)}")
    locked = record.get("locked", False)
    if not isinstance(locked, bool):
        return _skipped(ref, name, "invalid locked flag (must be true or false)")
    try:
        created = parse_creation_time(tags["creation_time"])
    except InvalidMetadataError as exc:
        return _skipped(ref, name, f"invalid creation_time: {exc}")
    try:
        ttl_hours = parse_ttl_hours(tags["ttl"])
    except InvalidMetadataError as exc:
        return _skipped(ref, name, f"invalid ttl: {exc}")

    expires_at = expiration_time(created, ttl_hours)
    return Classified(
        ref,
        name,
        Status.EXPIRED if is_expired(expires_at, now) else Status.ACTIVE,
        owner=str(tags["owner"]),
        pipeline_run_id=str(tags["pipeline_run_id"]),
        expires_at=expires_at,
        locked=locked,
    )


def _skipped(ref: str, name: str | None, reason: str) -> Classified:
    return Classified(ref, name, Status.SKIPPED, reason)


def _is_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_present(value: object) -> bool:
    """A tag is present unless it is null or a blank string; parsers judge its content."""
    return value is not None and not (isinstance(value, str) and not value.strip())
