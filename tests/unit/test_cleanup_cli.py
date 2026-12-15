"""Unit tests for the cleanup CLI: dry run, explicit execution, report, exit codes."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from tools.cleanup.cli import (
    EXIT_INVALID_INPUT,
    EXIT_OK,
    EXIT_PARTIAL_FAILURE,
    load_resources,
    main,
    run_cleanup,
)
from tools.cleanup.deletion import DeletionResult, SimulatedDeleter
from tools.cleanup.resources import Classified, Status

NOW = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
NOW_ARG = "2026-12-15T12:00:00Z"


def resource(
    name: str, *, created: str = "2026-12-01T00:00:00Z", ttl: str = "24", **extra: Any
) -> dict[str, Any]:
    return {
        "id": f"/rg/{name}",
        "name": name,
        "tags": {
            "owner": "qa",
            "purpose": "briefcam-automation",
            "creation_time": created,
            "ttl": ttl,
            "pipeline_run_id": "1",
        },
        **extra,
    }


class SpyDeleter(SimulatedDeleter):
    def __init__(self) -> None:
        self.calls: list[str] = []

    def delete(self, item: Classified) -> DeletionResult:
        self.calls.append(item.ref)
        return super().delete(item)


@pytest.fixture(autouse=True)
def _isolated_logging(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Send the CLI's log file to a temp directory."""
    monkeypatch.setenv("AUTOMATION_ARTIFACTS_DIR", str(tmp_path / "artifacts"))


def write_input(tmp_path: Path, records: Any) -> Path:
    path = tmp_path / "resources.json"
    path.write_text(json.dumps(records), encoding="utf-8")
    return path


def records() -> list[Any]:
    return [
        resource("briefcam-auto-expired-1"),
        resource("briefcam-auto-active", created="2026-12-15T11:00:00Z"),
        resource("briefcam-auto-locked", locked=True),
        resource("briefcam-auto-badttl", ttl="abc"),
        resource("unrelated-prod"),
    ]


# --- dry run is the default; execution is explicit ----------------------------------------


def test_dry_run_never_calls_the_deleter() -> None:
    spy = SpyDeleter()

    classified, deletions = run_cleanup(
        records(),
        purpose="briefcam-automation",
        name_prefix="briefcam-auto",
        now=NOW,
        execute=False,
        deleter=spy,
    )

    assert spy.calls == []
    assert deletions == []
    assert sum(item.status is Status.EXPIRED for item in classified) == 2


def test_execute_deletes_only_expired_in_scope_valid_resources() -> None:
    spy = SpyDeleter()

    _, deletions = run_cleanup(
        records(),
        purpose="briefcam-automation",
        name_prefix="briefcam-auto",
        now=NOW,
        execute=True,
        deleter=spy,
    )

    assert sorted(spy.calls) == ["/rg/briefcam-auto-expired-1", "/rg/briefcam-auto-locked"]
    assert {d.ref: d.succeeded for d in deletions} == {
        "/rg/briefcam-auto-expired-1": True,
        "/rg/briefcam-auto-locked": False,
    }


def test_cli_without_execute_reports_dry_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["--input", str(write_input(tmp_path, records())), "--now", NOW_ARG])

    out = capsys.readouterr().out
    assert code == EXIT_OK
    assert "DRY RUN (nothing is deleted)" in out
    assert "Simulated deletion results" not in out
    assert "re-run with --execute" in out


def test_cli_with_execute_reports_simulated_results_and_partial_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["--input", str(write_input(tmp_path, records())), "--execute", "--now", NOW_ARG])

    out = capsys.readouterr().out
    assert code == EXIT_PARTIAL_FAILURE
    assert "EXECUTE (simulated deletion)" in out
    assert "OK   /rg/briefcam-auto-expired-1: deleted (simulated)" in out
    assert "FAIL /rg/briefcam-auto-locked: refused: resource is locked" in out


def test_cli_execute_with_all_deletions_succeeding_returns_ok(tmp_path: Path) -> None:
    path = write_input(tmp_path, [resource("briefcam-auto-a")])

    assert main(["--input", str(path), "--execute", "--now", NOW_ARG]) == EXIT_OK


# --- report ------------------------------------------------------------------------------


def test_report_contains_counts_reasons_and_candidates(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["--input", str(write_input(tmp_path, records())), "--now", NOW_ARG])

    out = capsys.readouterr().out
    for expected in (
        "inspected    : 5",
        "out of scope : 1",
        "skipped      : 1",
        "active       : 1",
        "expired      : 2",
        "candidates   : 2",
        "/rg/briefcam-auto-badttl: invalid ttl",
        "evaluated: 2026-12-15T12:00:00Z",
    ):
        assert expected in out


def test_report_lists_candidates_oldest_expiry_first(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data = [
        resource("briefcam-auto-newer", created="2026-12-10T00:00:00Z"),
        resource("briefcam-auto-older", created="2026-12-01T00:00:00Z"),
    ]

    main(["--input", str(write_input(tmp_path, data)), "--now", NOW_ARG])

    out = capsys.readouterr().out
    assert out.index("briefcam-auto-older") < out.index("briefcam-auto-newer")


# --- scope options -----------------------------------------------------------------------


def test_custom_purpose_and_prefix_change_the_scope(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_input(tmp_path, records())

    main(["--input", str(path), "--now", NOW_ARG, "--name-prefix", "unrelated", "--purpose", "x"])

    assert "out of scope : 5" in capsys.readouterr().out


# --- exit codes for invalid input --------------------------------------------------------


def test_missing_file_is_invalid_input(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--input", str(tmp_path / "nope.json")]) == EXIT_INVALID_INPUT
    assert "Invalid input" in capsys.readouterr().err


@pytest.mark.parametrize("content", ["{not json", "", '{"resources": []}', '"text"', "42"])
def test_unusable_file_content_is_invalid_input(tmp_path: Path, content: str) -> None:
    path = tmp_path / "bad.json"
    path.write_text(content, encoding="utf-8")

    assert main(["--input", str(path)]) == EXIT_INVALID_INPUT


def test_directory_as_input_is_invalid_input(tmp_path: Path) -> None:
    assert main(["--input", str(tmp_path)]) == EXIT_INVALID_INPUT


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["--bogus"],
        ["--input"],
        ["--input", "x.json", "--now", "2026-12-15T10:00:00"],
        ["--input", "x.json", "--now", "yesterday"],
    ],
)
def test_bad_arguments_are_invalid_input(argv: list[str]) -> None:
    assert main(argv) == EXIT_INVALID_INPUT


def test_empty_list_succeeds_with_nothing_to_clean(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["--input", str(write_input(tmp_path, [])), "--execute", "--now", NOW_ARG])

    assert code == EXIT_OK
    assert "(nothing to delete)" in capsys.readouterr().out


def test_invalid_records_alone_do_not_fail_the_run(tmp_path: Path) -> None:
    path = write_input(tmp_path, [resource("briefcam-auto-x", ttl="abc"), "junk", None])

    assert main(["--input", str(path), "--execute", "--now", NOW_ARG]) == EXIT_OK


def test_unexpected_error_is_an_operational_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def explode(*_: object, **__: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr("tools.cleanup.cli.run_cleanup", explode)

    assert main(["--input", str(write_input(tmp_path, []))]) == 3
    assert "Unexpected failure" in capsys.readouterr().err


def test_load_resources_returns_the_array(tmp_path: Path) -> None:
    assert load_resources(write_input(tmp_path, [{"a": 1}])) == [{"a": 1}]


def test_shipped_example_file_classifies_as_documented() -> None:
    data = json.loads(Path("examples/azure_resources.json").read_text(encoding="utf-8"))

    classified, _ = run_cleanup(
        data,
        purpose="briefcam-automation",
        name_prefix="briefcam-auto",
        now=datetime(2026, 12, 15, 12, 0, tzinfo=UTC),
        execute=False,
    )

    counts = {status: sum(item.status is status for item in classified) for status in Status}
    assert counts == {
        Status.OUT_OF_SCOPE: 2,
        Status.SKIPPED: 4,
        Status.ACTIVE: 1,
        Status.EXPIRED: 3,
    }
