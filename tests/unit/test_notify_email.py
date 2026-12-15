"""Unit tests for the CI notification email: both variants, escaping and output format."""

import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from tools.notify.build_email import (
    KIND_FAILURE,
    KIND_SUCCESS,
    MAX_FAILURES_LISTED,
    Email,
    build_email,
    main,
    write_github_output,
)
from tools.pages.build_site import AUTHOR, RunInfo

NOW = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
SITE = "https://milestone.dvir-levy.dev"
INFO = RunInfo(
    commit="0123456789abcdef0123",
    branch="main",
    event="push",
    run_id="42",
    run_url="https://github.com/o/r/actions/runs/42",
    commit_url="https://github.com/o/r/commit/0123456789abcdef0123",
    pytest_exit_code="0",
)

JUNIT_GREEN = (
    '<testsuites><testsuite name="pytest" tests="3" failures="0" errors="0" skipped="0">'
    '<testcase classname="t.a" name="one"/><testcase classname="t.a" name="two"/>'
    '<testcase classname="t.a" name="three"/></testsuite></testsuites>'
)


def junit_red(count: int = 1) -> str:
    cases = "".join(
        f'<testcase classname="t.a" name="broken{i}"><failure message="boom &lt;b&gt;x{i}">'
        "trace</failure></testcase>"
        for i in range(count)
    )
    return (
        f'<testsuites><testsuite name="pytest" tests="{count + 1}" failures="{count}" '
        f'errors="0" skipped="0"><testcase classname="t.a" name="ok"/>{cases}'
        "</testsuite></testsuites>"
    )


def make_artifacts(tmp_path: Path, junit: str | None) -> Path:
    root = tmp_path / "artifacts"
    (root / "reports").mkdir(parents=True)
    if junit is not None:
        (root / "reports" / "junit.xml").write_text(junit, encoding="utf-8")
    return root


def render(tmp_path: Path, junit: str | None, **overrides: str) -> Email:
    info = RunInfo(**{**INFO.__dict__, **overrides})
    return build_email(make_artifacts(tmp_path, junit), info, SITE, "octocat", NOW)


def test_green_run_gives_the_success_email(tmp_path: Path) -> None:
    email = render(tmp_path, JUNIT_GREEN)

    assert email.kind == KIND_SUCCESS
    assert email.subject == "✅ Tests passed · BriefCam Automation · main@0123456"
    assert "Tests passed" in email.html
    assert "Failed tests" not in email.html
    assert "All 3 tests passed." in email.html


def test_red_run_gives_the_failure_email_with_the_failed_tests(tmp_path: Path) -> None:
    email = render(tmp_path, junit_red(2), pytest_exit_code="1")

    assert email.kind == KIND_FAILURE
    assert email.subject == "❌ Tests failed · BriefCam Automation · main@0123456"
    assert "Failed tests (2)" in email.html
    assert "t.a::broken0" in email.html
    assert "t.a::broken1" in email.html
    assert "Tests failed" in email.text


@pytest.mark.parametrize(
    ("junit", "exit_code", "title"),
    [
        (None, "0", "No test results"),
        ("<not-xml", "0", "No test results"),
        (JUNIT_GREEN, "1", "Tests failed"),
        (JUNIT_GREEN, "5", "Tests failed"),
    ],
    ids=["missing-report", "corrupt-report", "exit-code-1", "no-tests-collected-code"],
)
def test_anything_not_clearly_green_is_a_failure_email(
    tmp_path: Path, junit: str | None, exit_code: str, title: str
) -> None:
    email = render(tmp_path, junit, pytest_exit_code=exit_code)

    assert email.kind == KIND_FAILURE
    assert title in email.subject


def test_the_overview_tiles_show_the_totals(tmp_path: Path) -> None:
    email = render(tmp_path, JUNIT_GREEN)

    for label in ("Tests", "Passed", "Failed", "Errors", "Skipped", "Pass rate"):
        assert f">{label}</div>" in email.html
    assert ">100.0%</div>" in email.html


def test_the_email_links_to_the_full_report_and_credits_the_author(tmp_path: Path) -> None:
    email = render(tmp_path, JUNIT_GREEN)

    assert f'href="{SITE}"' in email.html
    assert "Open the full report" in email.html
    assert "Developed by" in email.html
    assert "Designed &amp; developed by <strong" in email.html
    assert email.html.count(AUTHOR) >= 2
    assert f"Full report: {SITE}" in email.text
    assert AUTHOR in email.text


def test_run_metadata_is_shown_with_links(tmp_path: Path) -> None:
    email = render(tmp_path, JUNIT_GREEN)

    assert 'href="https://github.com/o/r/commit/0123456789abcdef0123"' in email.html
    assert 'href="https://github.com/o/r/actions/runs/42"' in email.html
    assert "octocat" in email.html
    assert "2026-12-15 12:00:00" in email.html


def test_untrusted_text_is_escaped(tmp_path: Path) -> None:
    email = render(tmp_path, junit_red(1), pytest_exit_code="1", branch='x"><script>1</script>')

    assert "<script" not in email.html
    assert "&lt;b&gt;x0" in email.html
    assert '"><script>' not in email.html


def test_site_url_is_escaped_inside_the_attribute(tmp_path: Path) -> None:
    root = make_artifacts(tmp_path, JUNIT_GREEN)

    email = build_email(root, INFO, 'https://example.test/?a=1&b="2"', "", NOW)

    assert 'href="https://example.test/?a=1&amp;b=&quot;2&quot;"' in email.html


def test_the_subject_is_always_a_single_line(tmp_path: Path) -> None:
    email = render(tmp_path, JUNIT_GREEN, branch="main\nBcc: evil@example.test")

    assert "\n" not in email.subject
    assert "\r" not in email.subject


def test_a_long_failure_list_is_capped(tmp_path: Path) -> None:
    total = MAX_FAILURES_LISTED + 5
    email = render(tmp_path, junit_red(total), pytest_exit_code="1")

    assert f"Failed tests ({total})" in email.html
    assert "... and 5 more in the full report" in email.html
    assert email.html.count("t.a::broken") == MAX_FAILURES_LISTED


def test_the_email_is_self_contained(tmp_path: Path) -> None:
    html = render(tmp_path, junit_red(1), pytest_exit_code="1").html

    assert "<style" not in html
    assert "<script" not in html
    assert "<img" not in html
    assert " src=" not in html
    hosts = set(re.findall(r'href="(https?://[^"/]+)', html))
    assert hosts == {"https://milestone.dvir-levy.dev", "https://github.com"}


@pytest.mark.parametrize("url", ["javascript:alert(1)", "ftp://x", "", "https://a b"])
def test_a_non_http_site_url_is_rejected(tmp_path: Path, url: str) -> None:
    with pytest.raises(ValueError, match="http"):
        build_email(make_artifacts(tmp_path, JUNIT_GREEN), INFO, url)


def test_github_output_uses_a_heredoc_that_cannot_collide(tmp_path: Path) -> None:
    email = render(tmp_path, JUNIT_GREEN)
    out = tmp_path / "gh_output"

    write_github_output(out, email)

    text = out.read_text(encoding="utf-8")
    assert text.startswith(f"kind=success\nsubject={email.subject}\n")
    match = re.search(r"html<<(EOF_[0-9a-f]{32})\n(.*?)\n\1\n", text, re.DOTALL)
    assert match is not None
    assert match.group(2) == email.html
    assert re.search(r"text<<EOF_[0-9a-f]{32}\n", text)


def test_cli_writes_outputs_and_returns_zero_for_a_failed_run(tmp_path: Path) -> None:
    root = make_artifacts(tmp_path, junit_red(1))
    out = tmp_path / "gh_output"
    env = {
        "GITHUB_ACTOR": "octocat",
        "GITHUB_REPOSITORY": "o/r",
        "GITHUB_SERVER_URL": "https://github.com",
    }

    code = main(
        [
            "--artifacts",
            str(root),
            "--site-url",
            SITE,
            "--pytest-exit-code",
            "1",
            "--github-output",
            str(out),
            "--output-dir",
            str(tmp_path / "preview"),
        ],
        env,
    )

    assert code == 0
    assert "kind=failure" in out.read_text(encoding="utf-8")
    assert (tmp_path / "preview" / "email.html").is_file()
    assert (tmp_path / "preview" / "email.txt").is_file()


def test_cli_rejects_a_bad_site_url_with_exit_code_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = main(["--artifacts", str(tmp_path), "--site-url", "javascript:alert(1)"], {})

    assert code == 2
    assert "http" in capsys.readouterr().err


def test_a_missing_artifacts_directory_still_gives_a_failure_email(tmp_path: Path) -> None:
    email = build_email(tmp_path / "nope", INFO, SITE, "", NOW)

    assert email.kind == KIND_FAILURE
    assert "No test results" in email.subject
