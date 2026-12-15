"""Unit tests for resource classification and the safety rules (AUT-FR-45, AUT-FR-46)."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from tools.cleanup.resources import Classified, Status, classify_resource, classify_resources

NOW = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
PURPOSE = "briefcam-automation"
PREFIX = "briefcam-auto"
ResourceFactory = Callable[..., dict[str, Any]]


@pytest.fixture
def make_resource() -> ResourceFactory:
    """Build a valid, in-scope, expired resource; keyword arguments override top-level keys,
    ``tags=...`` overrides individual tags."""

    def build(**overrides: Any) -> dict[str, Any]:
        tag_overrides = overrides.pop("tags", {})
        tags = {
            "owner": "qa-team",
            "purpose": PURPOSE,
            "creation_time": "2026-12-01T00:00:00Z",
            "ttl": "24",
            "pipeline_run_id": "1001",
            **tag_overrides,
        }
        tags = {key: value for key, value in tags.items() if value is not ...}
        resource = {"id": "/rg/briefcam-auto-nightly-1001", "name": "briefcam-auto-nightly-1001"}
        return {**resource, "tags": tags, **overrides}

    return build


def classify(record: Any, index: int = 0) -> Classified:
    return classify_resource(record, index, purpose=PURPOSE, name_prefix=PREFIX, now=NOW)


def test_valid_expired_resource_is_a_candidate(make_resource: ResourceFactory) -> None:
    result = classify(make_resource())

    assert result.status is Status.EXPIRED
    assert result.expires_at == datetime(2026, 12, 2, tzinfo=UTC)
    assert (result.owner, result.pipeline_run_id) == ("qa-team", "1001")


def test_valid_unexpired_resource_is_active(make_resource: ResourceFactory) -> None:
    result = classify(make_resource(tags={"creation_time": "2026-12-15T11:00:00Z"}))

    assert result.status is Status.ACTIVE


# --- scope (AUT-FR-46): never touch what is not provably ours -----------------------------


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"tags": {"purpose": "production"}}, id="other-purpose"),
        pytest.param({"tags": {"purpose": ...}}, id="no-purpose-tag"),
        pytest.param({"name": "finance-prod"}, id="other-name-prefix"),
        pytest.param({"name": "my-briefcam-auto-x"}, id="prefix-must-be-at-start"),
        pytest.param({"name": "BRIEFCAM-AUTO-x"}, id="prefix-is-case-sensitive"),
    ],
)
def test_resource_not_matching_purpose_and_prefix_is_out_of_scope_even_if_expired(
    make_resource: ResourceFactory, overrides: dict[str, Any]
) -> None:
    assert classify(make_resource(**overrides)).status is Status.OUT_OF_SCOPE


def test_out_of_scope_resource_is_not_judged_on_its_metadata(
    make_resource: ResourceFactory,
) -> None:
    sloppy = make_resource(
        name="finance-prod", tags={"creation_time": "garbage", "ttl": "abc", "owner": ...}
    )

    assert classify(sloppy).status is Status.OUT_OF_SCOPE


# --- invalid metadata (AUT-FR-45): skipped with a reason, never a candidate ---------------


@pytest.mark.parametrize(
    ("tags", "reason"),
    [
        pytest.param({"creation_time": "2026-12-01T00:00:00"}, "invalid creation_time", id="naive"),
        pytest.param({"creation_time": "garbage"}, "invalid creation_time", id="not-iso"),
        pytest.param({"creation_time": 1765794600}, "invalid creation_time", id="not-a-string"),
        pytest.param({"ttl": "abc"}, "invalid ttl", id="ttl-not-a-number"),
        pytest.param({"ttl": "0"}, "invalid ttl", id="ttl-zero"),
        pytest.param({"ttl": "-5"}, "invalid ttl", id="ttl-negative"),
        pytest.param({"ttl": "1.5"}, "invalid ttl", id="ttl-fractional"),
        pytest.param({"ttl": "999999999"}, "invalid ttl", id="ttl-unsupported-huge"),
        pytest.param({"owner": ...}, "missing tag(s): owner", id="no-owner"),
        pytest.param({"pipeline_run_id": ...}, "missing tag(s): pipeline_run_id", id="no-run-id"),
        pytest.param({"creation_time": ...}, "missing tag(s): creation_time", id="no-creation"),
        pytest.param({"ttl": ...}, "missing tag(s): ttl", id="no-ttl"),
        pytest.param({"owner": "  "}, "missing tag(s): owner", id="blank-owner"),
    ],
)
def test_in_scope_resource_with_invalid_metadata_is_skipped_with_reason(
    make_resource: ResourceFactory, tags: dict[str, Any], reason: str
) -> None:
    result = classify(make_resource(tags=tags))

    assert result.status is Status.SKIPPED
    assert reason in (result.reason or "")


@pytest.mark.parametrize(
    ("record", "reason"),
    [
        pytest.param("a string", "not a JSON object", id="not-an-object"),
        pytest.param(None, "not a JSON object", id="null"),
        pytest.param(["list"], "not a JSON object", id="list"),
        pytest.param({"name": "briefcam-auto-x", "tags": {}}, "id", id="no-id"),
        pytest.param({"id": "/rg/x", "tags": {}}, "name", id="no-name"),
        pytest.param({"id": "/rg/x", "name": "briefcam-auto-x"}, "tags", id="no-tags"),
        pytest.param({"id": "/rg/x", "name": "briefcam-auto-x", "tags": []}, "tags", id="bad-tags"),
        pytest.param({"id": 7, "name": "briefcam-auto-x", "tags": {}}, "id", id="numeric-id"),
    ],
)
def test_structurally_unusable_record_is_skipped(record: Any, reason: str) -> None:
    result = classify(record, index=3)

    assert result.status is Status.SKIPPED
    assert reason in (result.reason or "")


def test_skipped_record_without_id_is_referenced_by_position() -> None:
    assert classify({"name": "briefcam-auto-x", "tags": {}}, index=3).ref == "#3"


@pytest.mark.parametrize("locked", ["yes", 1, "true", None])
def test_non_boolean_locked_flag_is_skipped(make_resource: ResourceFactory, locked: Any) -> None:
    assert classify(make_resource(locked=locked)).status is Status.SKIPPED


def test_locked_flag_is_carried_through(make_resource: ResourceFactory) -> None:
    assert classify(make_resource(locked=True)).locked is True
    assert classify(make_resource()).locked is False


def test_classification_keeps_input_order_and_counts(make_resource: ResourceFactory) -> None:
    records = [
        make_resource(),
        make_resource(name="other"),
        make_resource(tags={"ttl": "abc"}),
        "junk",
    ]

    results = classify_resources(records, purpose=PURPOSE, name_prefix=PREFIX, now=NOW)

    assert [item.status for item in results] == [
        Status.EXPIRED,
        Status.OUT_OF_SCOPE,
        Status.SKIPPED,
        Status.SKIPPED,
    ]


def test_integer_ttl_tag_is_accepted(make_resource: ResourceFactory) -> None:
    assert classify(make_resource(tags={"ttl": 24})).status is Status.EXPIRED
