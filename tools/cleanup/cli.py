"""Command-line entry point: report and (simulate) cleanup of expired Azure test environments.

Usage:
    python -m tools.cleanup.cli --input examples/azure_resources.json            # dry run
    python -m tools.cleanup.cli --input examples/azure_resources.json --execute  # simulated

Exit codes:
    0  success (including nothing to clean, and invalid records that were safely skipped)
    1  partial failure: at least one simulated deletion failed
    2  invalid input: missing or unreadable file, invalid JSON, wrong shape, bad arguments
    3  unexpected operational failure
"""

import argparse
import json
import logging
import sys
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from briefcam_automation.config import load_settings
from briefcam_automation.exceptions import ConfigurationError
from briefcam_automation.logging_config import configure_logging
from tools.cleanup.deletion import DeletionResult, SimulatedDeleter
from tools.cleanup.expiration import InvalidMetadataError, parse_creation_time
from tools.cleanup.resources import Classified, Status, classify_resources

EXIT_OK = 0
EXIT_PARTIAL_FAILURE = 1
EXIT_INVALID_INPUT = 2
EXIT_OPERATIONAL_FAILURE = 3

DEFAULT_PURPOSE = "briefcam-automation"
DEFAULT_NAME_PREFIX = "briefcam-auto"
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

logger = logging.getLogger(__name__)


class InputError(Exception):
    """The input file cannot be used."""


def _utc_instant(value: str) -> datetime:
    try:
        return parse_creation_time(value)
    except InvalidMetadataError as exc:
        raise argparse.ArgumentTypeError(str(exc).replace("creation_time", "--now")) from exc


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser. Dry run is the default."""
    parser = argparse.ArgumentParser(
        prog="python -m tools.cleanup.cli",
        description="Find expired Azure test environments in a JSON file. Dry run by default; "
        "--execute performs a SIMULATED deletion only (no Azure call is ever made).",
    )
    parser.add_argument("--input", required=True, type=Path, help="JSON file with the resources.")
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Simulate deleting the expired resources (default: report only).",
    )
    parser.add_argument(
        "--purpose",
        default=DEFAULT_PURPOSE,
        help=f"Only resources with this purpose tag are in scope (default {DEFAULT_PURPOSE}).",
    )
    parser.add_argument(
        "--name-prefix",
        default=DEFAULT_NAME_PREFIX,
        help="Only resource names starting with this are in scope "
        f"(default {DEFAULT_NAME_PREFIX}).",
    )
    parser.add_argument(
        "--now",
        type=_utc_instant,
        default=None,
        help="Evaluate expiry at this ISO-8601 UTC instant (default: the current time).",
    )
    return parser


def load_resources(path: Path) -> list[Any]:
    """Read the input file: a JSON array of resource objects.

    Raises:
        InputError: Missing or unreadable file, invalid JSON, or the wrong top-level shape.
    """
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc.strerror or type(exc).__name__}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(data, list):
        raise InputError(f"{path} must contain a JSON array of resources")
    return data


def render_report(
    classified: Sequence[Classified],
    *,
    now: datetime,
    execute: bool,
    deletions: Sequence[DeletionResult],
) -> str:
    """Render the human-readable report."""
    counts = Counter(item.status for item in classified)
    candidates = sorted(
        (item for item in classified if item.status is Status.EXPIRED),
        key=lambda item: (item.expires_at, item.ref),
    )
    mode = "EXECUTE (simulated deletion)" if execute else "DRY RUN (nothing is deleted)"
    lines = [
        "Cleanup report",
        f"  mode     : {mode}",
        f"  evaluated: {now.strftime(TIME_FORMAT)}",
        "",
        f"  inspected    : {len(classified)}",
        f"  out of scope : {counts[Status.OUT_OF_SCOPE]}",
        f"  skipped      : {counts[Status.SKIPPED]}",
        f"  active       : {counts[Status.ACTIVE]}",
        f"  expired      : {counts[Status.EXPIRED]}",
        f"  candidates   : {len(candidates)}",
    ]
    skipped = [item for item in classified if item.status is Status.SKIPPED]
    if skipped:
        lines += ["", "Skipped (never deleted):"]
        lines += [f"  - {item.ref}: {item.reason}" for item in skipped]
    if candidates:
        heading = "Cleanup candidates:" if not execute else "Cleanup candidates (expired):"
        lines += ["", heading]
        lines += [
            f"  - {item.ref} (owner={item.owner}, run={item.pipeline_run_id}, "
            f"expired {item.expires_at.strftime(TIME_FORMAT)})"
            for item in candidates
        ]
    if execute:
        lines += ["", "Simulated deletion results:"]
        lines += [
            f"  - {'OK  ' if result.succeeded else 'FAIL'} {result.ref}: {result.message}"
            for result in deletions
        ] or ["  (nothing to delete)"]
    elif candidates:
        lines += ["", "Dry run: re-run with --execute to simulate deleting the candidates."]
    return "\n".join(lines) + "\n"


def run_cleanup(
    records: Sequence[Any],
    *,
    purpose: str,
    name_prefix: str,
    now: datetime,
    execute: bool,
    deleter: SimulatedDeleter | None = None,
) -> tuple[list[Classified], list[DeletionResult]]:
    """Classify the records and, only when ``execute`` is true, simulate deleting candidates."""
    classified = classify_resources(records, purpose=purpose, name_prefix=name_prefix, now=now)
    deletions: list[DeletionResult] = []
    if execute:
        active_deleter = deleter or SimulatedDeleter()
        candidates = sorted(
            (item for item in classified if item.status is Status.EXPIRED),
            key=lambda item: (item.expires_at, item.ref),
        )
        deletions = [active_deleter.delete(item) for item in candidates]
    return classified, deletions


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return the process exit code."""
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as exc:  # argparse exits with 2 on bad arguments (and 0 for --help)
        return int(exc.code) if isinstance(exc.code, int) else EXIT_INVALID_INPUT

    try:
        settings = load_settings()
        configure_logging(settings.log_level, settings.logs_dir)
        now = args.now or datetime.now(UTC)
        logger.info(
            "Cleanup started: input=%s execute=%s purpose=%s prefix=%s now=%s",
            args.input,
            args.execute,
            args.purpose,
            args.name_prefix,
            now.strftime(TIME_FORMAT),
        )
        records = load_resources(args.input)
        classified, deletions = run_cleanup(
            records,
            purpose=args.purpose,
            name_prefix=args.name_prefix,
            now=now,
            execute=args.execute,
        )
    except InputError as exc:
        logger.error("Invalid input: %s", exc)
        sys.stderr.write(f"Invalid input: {exc}\n")
        return EXIT_INVALID_INPUT
    except ConfigurationError as exc:
        sys.stderr.write(f"Configuration error: {exc}\n")
        return EXIT_OPERATIONAL_FAILURE
    except Exception:
        logger.exception("Unexpected failure")
        sys.stderr.write("Unexpected failure; see the log for details.\n")
        return EXIT_OPERATIONAL_FAILURE

    sys.stdout.write(render_report(classified, now=now, execute=args.execute, deletions=deletions))
    failed = [result for result in deletions if not result.succeeded]
    if failed:
        logger.error("%d simulated deletion(s) failed", len(failed))
        return EXIT_PARTIAL_FAILURE
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
