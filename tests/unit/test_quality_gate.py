"""Unit tests for the quality gate (AUT-FR-33)."""

from collections.abc import Callable
from pathlib import Path

import pytest
from tools.quality_gate import (
    EXIT_CONFIG,
    EXIT_INFRASTRUCTURE,
    EXIT_PASS,
    EXIT_THRESHOLDS,
    JunitTotals,
    ReportError,
    evaluate,
    main,
    parse_junit,
)

JunitWriter = Callable[..., Path]


@pytest.fixture
def write_junit(tmp_path: Path) -> JunitWriter:
    """Write a pytest-style JUnit file and return its path."""

    def write(tests: int = 10, failures: int = 0, errors: int = 0, skipped: int = 0) -> Path:
        path = tmp_path / "junit.xml"
        path.write_text(
            '<?xml version="1.0" encoding="utf-8"?><testsuites name="pytest tests">'
            f'<testsuite name="pytest" errors="{errors}" failures="{failures}" '
            f'skipped="{skipped}" tests="{tests}" time="1.0"></testsuite></testsuites>',
            encoding="utf-8",
        )
        return path

    return write


def run_gate(junit: Path, pytest_exit_code: int, **env: str) -> int:
    argv = ["--junit", str(junit), "--pytest-exit-code", str(pytest_exit_code)]
    return main(argv, env)


# --- spec scenarios -----------------------------------------------------------------------


def test_all_tests_passing_passes(write_junit: JunitWriter) -> None:
    assert run_gate(write_junit(tests=10), 0) == EXIT_PASS


def test_one_failure_with_default_thresholds_fails_thresholds(write_junit: JunitWriter) -> None:
    assert run_gate(write_junit(tests=10, failures=1), 1) == EXIT_THRESHOLDS


def test_one_failure_passes_with_relaxed_thresholds(write_junit: JunitWriter) -> None:
    env = {"MIN_PASS_RATE": "90", "MAX_FAILURES": "1"}

    assert run_gate(write_junit(tests=10, failures=1), 1, **env) == EXIT_PASS


def test_missing_report_is_infrastructure_even_with_zero_threshold(tmp_path: Path) -> None:
    assert run_gate(tmp_path / "nope.xml", 0, MIN_PASS_RATE="0") == EXIT_INFRASTRUCTURE


def test_zero_collected_tests_is_infrastructure(write_junit: JunitWriter) -> None:
    assert run_gate(write_junit(tests=0), 0, MIN_PASS_RATE="0") == EXIT_INFRASTRUCTURE


def test_test_errors_are_infrastructure_even_with_zero_threshold(write_junit: JunitWriter) -> None:
    env = {"MIN_PASS_RATE": "0", "MAX_FAILURES": "99"}

    assert run_gate(write_junit(tests=10, errors=1), 1, **env) == EXIT_INFRASTRUCTURE


def test_out_of_range_pass_rate_is_a_config_error(write_junit: JunitWriter) -> None:
    assert run_gate(write_junit(), 0, MIN_PASS_RATE="150") == EXIT_CONFIG


# --- evaluate() ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("totals", "pytest_exit", "min_rate", "max_failures", "expected"),
    [
        pytest.param(JunitTotals(10, 0, 0, 0), 0, 100, 0, EXIT_PASS, id="all-pass"),
        pytest.param(JunitTotals(10, 1, 0, 0), 1, 90, 1, EXIT_PASS, id="relaxed-pass"),
        pytest.param(JunitTotals(10, 1, 0, 0), 1, 100, 5, EXIT_THRESHOLDS, id="rate-too-low"),
        pytest.param(JunitTotals(10, 2, 0, 0), 1, 0, 1, EXIT_THRESHOLDS, id="too-many-failures"),
        pytest.param(JunitTotals(10, 1, 0, 0), 1, 90, 1, EXIT_PASS, id="exactly-at-rate-limit"),
        pytest.param(JunitTotals(10, 0, 0, 10), 0, 0, 0, EXIT_INFRASTRUCTURE, id="all-skipped"),
        pytest.param(JunitTotals(10, 0, 0, 2), 0, 100, 0, EXIT_PASS, id="skips-not-counted"),
        pytest.param(JunitTotals(10, 0, 0, 0), 2, 0, 99, EXIT_INFRASTRUCTURE, id="interrupted"),
        pytest.param(JunitTotals(10, 0, 0, 0), 3, 0, 99, EXIT_INFRASTRUCTURE, id="internal-error"),
        pytest.param(JunitTotals(10, 0, 0, 0), 5, 0, 99, EXIT_INFRASTRUCTURE, id="none-collected"),
        pytest.param(JunitTotals(10, 1, 0, 0), 0, 0, 99, EXIT_INFRASTRUCTURE, id="exit0-but-fails"),
        pytest.param(JunitTotals(10, 0, 0, 0), 1, 0, 99, EXIT_INFRASTRUCTURE, id="exit1-no-fails"),
        pytest.param(None, 0, 0, 99, EXIT_INFRASTRUCTURE, id="no-report"),
    ],
)
def test_evaluate_classification(
    totals: JunitTotals | None,
    pytest_exit: int,
    min_rate: float,
    max_failures: int,
    expected: int,
) -> None:
    assert evaluate(totals, pytest_exit, min_rate, max_failures).exit_code == expected


def test_pass_rate_excludes_skipped_tests() -> None:
    result = evaluate(JunitTotals(tests=10, failures=1, errors=0, skipped=2), 1, 80, 1)

    assert result.pass_rate == pytest.approx(87.5)  # 7 passed of 8 executed
    assert result.exit_code == EXIT_PASS


def test_infrastructure_reasons_are_all_reported() -> None:
    result = evaluate(JunitTotals(10, 0, 2, 0), 3, 0, 99)

    assert len(result.reasons) >= 2
    assert any("exited with code 3" in reason for reason in result.reasons)
    assert any("error" in reason for reason in result.reasons)


# --- parse_junit() ------------------------------------------------------------------------


def test_parse_sums_multiple_suites(tmp_path: Path) -> None:
    path = tmp_path / "junit.xml"
    path.write_text(
        "<testsuites>"
        '<testsuite tests="3" failures="1" errors="0" skipped="0"/>'
        '<testsuite tests="4" failures="0" errors="1" skipped="2"/>'
        "</testsuites>"
    )

    assert parse_junit(path) == JunitTotals(tests=7, failures=1, errors=1, skipped=2)


def test_parse_accepts_a_bare_testsuite_root(tmp_path: Path) -> None:
    path = tmp_path / "junit.xml"
    path.write_text('<testsuite tests="2" failures="0" errors="0"/>')

    assert parse_junit(path).tests == 2


@pytest.mark.parametrize(
    "content",
    [
        pytest.param("not xml at all", id="not-xml"),
        pytest.param("", id="empty"),
        pytest.param("<testsuites/>", id="no-suites"),
        pytest.param('<testsuites><testsuite failures="0"/></testsuites>', id="no-tests-count"),
        pytest.param('<testsuites><testsuite tests="x"/></testsuites>', id="non-numeric"),
    ],
)
def test_unusable_report_raises_report_error(tmp_path: Path, content: str) -> None:
    path = tmp_path / "junit.xml"
    path.write_text(content)

    with pytest.raises(ReportError):
        parse_junit(path)


@pytest.mark.parametrize("content", ["garbage", "<testsuites/>"])
def test_unusable_report_makes_the_gate_fail_as_infrastructure(
    tmp_path: Path, content: str
) -> None:
    path = tmp_path / "junit.xml"
    path.write_text(content)

    assert run_gate(path, 0, MIN_PASS_RATE="0") == EXIT_INFRASTRUCTURE


# --- configuration ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "env",
    [
        {"MIN_PASS_RATE": "-1"},
        {"MIN_PASS_RATE": "101"},
        {"MIN_PASS_RATE": "abc"},
        {"MIN_PASS_RATE": "nan"},
        {"MAX_FAILURES": "-1"},
        {"MAX_FAILURES": "1.5"},
        {"MAX_FAILURES": "many"},
    ],
)
def test_invalid_threshold_values_are_config_errors(
    write_junit: JunitWriter, env: dict[str, str]
) -> None:
    assert run_gate(write_junit(), 0, **env) == EXIT_CONFIG


def test_missing_pytest_exit_code_is_a_config_error(write_junit: JunitWriter) -> None:
    assert main(["--junit", str(write_junit())], {}) == EXIT_CONFIG


def test_non_numeric_pytest_exit_code_is_a_config_error(write_junit: JunitWriter) -> None:
    assert run_gate(write_junit(), "abc") == EXIT_CONFIG  # type: ignore[arg-type]


def test_unknown_argument_is_a_config_error_not_argparse_exit_two(
    write_junit: JunitWriter,
) -> None:
    assert (
        main(["--junit", str(write_junit()), "--bogus"], {"PYTEST_EXIT_CODE": "0"}) == EXIT_CONFIG
    )


def test_pytest_exit_code_can_come_from_the_environment(write_junit: JunitWriter) -> None:
    assert main(["--junit", str(write_junit())], {"PYTEST_EXIT_CODE": "0"}) == EXIT_PASS


def test_arguments_override_environment_variables(write_junit: JunitWriter) -> None:
    argv = ["--junit", str(write_junit(failures=1)), "--pytest-exit-code", "1"]
    argv += ["--min-pass-rate", "50", "--max-failures", "1"]

    assert main(argv, {"MIN_PASS_RATE": "100", "MAX_FAILURES": "0"}) == EXIT_PASS


# --- output -------------------------------------------------------------------------------


def test_gate_prints_a_readable_verdict(
    write_junit: JunitWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    run_gate(write_junit(tests=10, failures=1), 1)

    out = capsys.readouterr().out
    assert "THRESHOLDS_NOT_MET" in out
    assert "90.00%" in out
    assert "below the minimum 100%" in out


def test_gate_appends_markdown_to_the_github_step_summary(
    write_junit: JunitWriter, tmp_path: Path
) -> None:
    summary = tmp_path / "summary.md"
    summary.write_text("existing\n")

    run_gate(write_junit(), 0, GITHUB_STEP_SUMMARY=str(summary))

    content = summary.read_text()
    assert content.startswith("existing\n")
    assert "Quality gate: PASS" in content


def test_unwritable_step_summary_does_not_change_the_verdict(
    write_junit: JunitWriter, tmp_path: Path
) -> None:
    result = run_gate(write_junit(), 0, GITHUB_STEP_SUMMARY=str(tmp_path / "no" / "dir" / "s.md"))

    assert result == EXIT_PASS


def test_unexpected_gate_error_is_infrastructure_not_a_threshold_failure(
    write_junit: JunitWriter, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def explode(*_: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr("tools.quality_gate.evaluate", explode)

    assert run_gate(write_junit(), 0) == EXIT_INFRASTRUCTURE
    assert "internal error" in capsys.readouterr().err
