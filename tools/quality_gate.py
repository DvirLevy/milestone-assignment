"""Quality gate: decide from the JUnit report and pytest's exit code whether a run passes.

Test failures are judged against configurable thresholds. Infrastructure problems (broken or
missing report, nothing executed, test errors, pytest crashing, report and exit code
disagreeing) always fail the gate, whatever the thresholds, so a relaxed threshold can never
turn an infrastructure failure into a green build.

Exit codes:
    0  gate passed
    1  tests ran but the thresholds were not met
    2  infrastructure or report problem
    3  invalid gate configuration

Standard library only, so it runs in CI before any dependency is installed.
"""

import argparse
import math
import os
import sys
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn

EXIT_PASS = 0
EXIT_THRESHOLDS = 1
EXIT_INFRASTRUCTURE = 2
EXIT_CONFIG = 3

PYTEST_EXIT_OK = 0
PYTEST_EXIT_TESTS_FAILED = 1
DEFAULT_JUNIT_PATH = Path("artifacts/reports/junit.xml")
DEFAULT_MIN_PASS_RATE = 100.0
DEFAULT_MAX_FAILURES = 0
ENV_MIN_PASS_RATE = "MIN_PASS_RATE"
ENV_MAX_FAILURES = "MAX_FAILURES"
ENV_PYTEST_EXIT_CODE = "PYTEST_EXIT_CODE"
ENV_STEP_SUMMARY = "GITHUB_STEP_SUMMARY"
_EPSILON = 1e-9


class ConfigError(Exception):
    """The gate was configured with invalid values."""


class ReportError(Exception):
    """The JUnit report is missing or cannot be understood."""


@dataclass(frozen=True)
class JunitTotals:
    """Counts summed over every test suite in a JUnit report."""

    tests: int
    failures: int
    errors: int
    skipped: int

    @property
    def executed(self) -> int:
        """Tests that actually ran (skipped ones are neither passes nor failures)."""
        return self.tests - self.skipped

    @property
    def passed(self) -> int:
        """Executed tests that neither failed nor errored."""
        return self.executed - self.failures - self.errors


@dataclass(frozen=True)
class GateConfig:
    """Validated gate settings."""

    junit_path: Path
    pytest_exit_code: int
    min_pass_rate: float
    max_failures: int


@dataclass(frozen=True)
class GateResult:
    """Outcome of one gate evaluation."""

    exit_code: int
    verdict: str
    reasons: tuple[str, ...]
    totals: JunitTotals | None = None
    pass_rate: float | None = None


def parse_junit(path: Path) -> JunitTotals:
    """Read the totals from a JUnit XML file.

    Raises:
        ReportError: The file is missing, is not valid JUnit XML, or has no test suites.
    """
    if not path.is_file():
        raise ReportError(f"JUnit report not found: {path}")
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        raise ReportError(f"JUnit report is not valid XML: {path}: {exc}") from exc

    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    if not suites:
        raise ReportError(f"JUnit report contains no test suites: {path}")
    try:
        return JunitTotals(
            tests=sum(int(suite.attrib["tests"]) for suite in suites),
            failures=sum(int(suite.attrib.get("failures", 0)) for suite in suites),
            errors=sum(int(suite.attrib.get("errors", 0)) for suite in suites),
            skipped=sum(int(suite.attrib.get("skipped", 0)) for suite in suites),
        )
    except (KeyError, ValueError) as exc:
        raise ReportError(f"JUnit test suite has missing or non-numeric counts: {path}") from exc


def evaluate(
    totals: JunitTotals | None, pytest_exit_code: int, min_pass_rate: float, max_failures: int
) -> GateResult:
    """Classify a run. ``totals`` is ``None`` when the report could not be read."""
    infrastructure = _infrastructure_problems(totals, pytest_exit_code)
    if infrastructure or totals is None:
        return GateResult(EXIT_INFRASTRUCTURE, "INFRASTRUCTURE_FAILURE", tuple(infrastructure))

    pass_rate = 100.0 * totals.passed / totals.executed
    reasons = []
    if pass_rate + _EPSILON < min_pass_rate:
        reasons.append(f"pass rate {pass_rate:.2f}% is below the minimum {min_pass_rate:g}%")
    if totals.failures > max_failures:
        reasons.append(f"{totals.failures} failure(s) exceed the maximum of {max_failures}")
    if reasons:
        return GateResult(EXIT_THRESHOLDS, "THRESHOLDS_NOT_MET", tuple(reasons), totals, pass_rate)
    return GateResult(EXIT_PASS, "PASS", (), totals, pass_rate)


def _infrastructure_problems(totals: JunitTotals | None, pytest_exit_code: int) -> list[str]:
    problems = []
    if pytest_exit_code not in (PYTEST_EXIT_OK, PYTEST_EXIT_TESTS_FAILED):
        problems.append(
            f"pytest exited with code {pytest_exit_code} "
            "(only 0 = passed and 1 = tests failed are results; anything else is not)"
        )
    if totals is None:
        problems.append("test results are unavailable")
        return problems
    if totals.executed <= 0:
        problems.append(
            f"no tests were executed ({totals.tests} collected, {totals.skipped} skipped)"
        )
    if totals.errors > 0:
        problems.append(f"{totals.errors} test error(s): setup or teardown failed")
    if pytest_exit_code == PYTEST_EXIT_OK and (totals.failures or totals.errors):
        problems.append("pytest reported success but the report contains failures")
    if pytest_exit_code == PYTEST_EXIT_TESTS_FAILED and not (totals.failures or totals.errors):
        problems.append("pytest reported failures but the report contains none")
    return problems


class _GateArgumentParser(argparse.ArgumentParser):
    """Report usage errors as configuration errors (argparse's own exit code 2 means 'infra')."""

    def error(self, message: str) -> NoReturn:
        raise ConfigError(message)


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser. Environment variables supply the defaults."""
    parser = _GateArgumentParser(
        prog="python tools/quality_gate.py",
        description="Evaluate a pytest run: thresholds for failures, hard stop on infrastructure.",
    )
    parser.add_argument("--junit", type=Path, default=DEFAULT_JUNIT_PATH, help="JUnit XML path.")
    parser.add_argument(
        "--pytest-exit-code", help=f"Exit code of the pytest run (env {ENV_PYTEST_EXIT_CODE})."
    )
    parser.add_argument(
        "--min-pass-rate", help=f"Minimum pass percentage 0-100 (env {ENV_MIN_PASS_RATE})."
    )
    parser.add_argument(
        "--max-failures", help=f"Maximum allowed failures (env {ENV_MAX_FAILURES})."
    )
    return parser


def load_config(argv: Sequence[str], env: Mapping[str, str]) -> GateConfig:
    """Combine arguments (highest priority) and environment variables, then validate.

    Raises:
        ConfigError: A value is missing, malformed or out of range.
    """
    args = build_parser().parse_args(argv)
    min_pass_rate = _parse_number(
        "min pass rate",
        args.min_pass_rate or env.get(ENV_MIN_PASS_RATE) or DEFAULT_MIN_PASS_RATE,
        float,
    )
    max_failures = _parse_number(
        "max failures", args.max_failures or env.get(ENV_MAX_FAILURES) or DEFAULT_MAX_FAILURES, int
    )
    raw_exit_code = args.pytest_exit_code or env.get(ENV_PYTEST_EXIT_CODE)
    if raw_exit_code is None:
        raise ConfigError(
            f"the pytest exit code is required (--pytest-exit-code or {ENV_PYTEST_EXIT_CODE})"
        )
    pytest_exit_code = _parse_number("pytest exit code", raw_exit_code, int)

    if not math.isfinite(min_pass_rate) or not 0 <= min_pass_rate <= 100:
        raise ConfigError(f"min pass rate must be between 0 and 100, got {min_pass_rate}")
    if max_failures < 0:
        raise ConfigError(f"max failures must be 0 or more, got {max_failures}")
    return GateConfig(args.junit, pytest_exit_code, min_pass_rate, max_failures)


def _parse_number[T: (int, float)](label: str, raw: object, kind: type[T]) -> T:
    try:
        return kind(raw)  # type: ignore[call-arg]
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{label} must be a number, got {raw!r}") from exc


def format_text(result: GateResult, config: GateConfig) -> str:
    """Plain-text report for the console."""
    lines = [
        f"Quality gate: {result.verdict} (exit {result.exit_code})",
        f"  pytest exit code : {config.pytest_exit_code}",
        f"  thresholds       : min pass rate {config.min_pass_rate:g}%, "
        f"max failures {config.max_failures}",
    ]
    if result.totals:
        totals = result.totals
        lines.append(
            f"  results          : {totals.tests} collected, {totals.passed} passed, "
            f"{totals.failures} failed, {totals.errors} errors, {totals.skipped} skipped"
        )
    if result.pass_rate is not None:
        lines.append(f"  pass rate        : {result.pass_rate:.2f}%")
    lines.extend(f"  - {reason}" for reason in result.reasons)
    return "\n".join(lines)


def format_markdown(result: GateResult, config: GateConfig) -> str:
    """Markdown summary for the GitHub Actions job summary."""
    icon = "✅" if result.exit_code == EXIT_PASS else "❌"
    rows = [
        f"## {icon} Quality gate: {result.verdict}",
        "",
        "| | |",
        "|---|---|",
        f"| Pytest exit code | {config.pytest_exit_code} |",
        f"| Thresholds | min pass rate {config.min_pass_rate:g}%, "
        f"max failures {config.max_failures} |",
    ]
    if result.totals:
        totals = result.totals
        rows.append(
            f"| Results | {totals.tests} collected, {totals.passed} passed, "
            f"{totals.failures} failed, {totals.errors} errors, {totals.skipped} skipped |"
        )
    if result.pass_rate is not None:
        rows.append(f"| Pass rate | {result.pass_rate:.2f}% |")
    if result.reasons:
        rows.extend(["", *[f"- {reason}" for reason in result.reasons]])
    return "\n".join(rows) + "\n"


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    """Run the gate and return its exit code."""
    environment = os.environ if env is None else env
    try:
        config = load_config(sys.argv[1:] if argv is None else argv, environment)
    except ConfigError as exc:
        sys.stderr.write(f"Quality gate configuration error: {exc}\n")
        return EXIT_CONFIG

    try:
        result = _run_gate(config)
    except Exception as exc:
        sys.stderr.write(f"Quality gate internal error: {type(exc).__name__}: {exc}\n")
        return EXIT_INFRASTRUCTURE

    sys.stdout.write(format_text(result, config) + "\n")
    _write_step_summary(format_markdown(result, config), environment)
    return result.exit_code


def _run_gate(config: GateConfig) -> GateResult:
    try:
        totals: JunitTotals | None = parse_junit(config.junit_path)
        report_problem = None
    except ReportError as exc:
        totals, report_problem = None, str(exc)

    result = evaluate(totals, config.pytest_exit_code, config.min_pass_rate, config.max_failures)
    if report_problem:
        result = GateResult(result.exit_code, result.verdict, (report_problem, *result.reasons))
    return result


def _write_step_summary(markdown: str, env: Mapping[str, str]) -> None:
    summary_path = env.get(ENV_STEP_SUMMARY)
    if not summary_path:
        return
    try:
        with Path(summary_path).open("a", encoding="utf-8") as handle:
            handle.write(markdown)
    except OSError as exc:
        sys.stderr.write(f"Could not write the job summary: {exc}\n")


if __name__ == "__main__":
    sys.exit(main())
