"""Unit tests for the GitHub Pages site builder: tabs, verdicts, escaping and missing artifacts."""

import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from tools.pages import build_site as site
from tools.pages.build_site import RunInfo, Tab, build_site, build_tabs, main, render_page

NOW = datetime(2026, 12, 15, 12, 0, 0, tzinfo=UTC)
TAB_IDS = ["overview", "reports", "coverage", "logs", "screenshots", "introductions"]

JUNIT_GREEN = (
    '<testsuites><testsuite name="pytest" tests="3" failures="0" errors="0" skipped="0">'
    '<testcase classname="t.a" name="one"/><testcase classname="t.a" name="two"/>'
    '<testcase classname="t.a" name="three"/></testsuite></testsuites>'
)
JUNIT_RED = (
    '<testsuites><testsuite name="pytest" tests="2" failures="1" errors="0" skipped="0">'
    '<testcase classname="t.a" name="ok"/>'
    '<testcase classname="t.a" name="broken"><failure message="boom &lt;b&gt;x">trace</failure>'
    "</testcase></testsuite></testsuites>"
)
COVERAGE_XML = (
    '<coverage lines-valid="80" lines-covered="70" branches-valid="20" branches-covered="18"/>'
)


def write(path: Path, text: str | bytes = "") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def artifacts(tmp_path: Path) -> Path:
    """A complete artifacts tree laid out exactly like a real run."""
    root = tmp_path / "artifacts"
    write(root / "reports/junit.xml", JUNIT_GREEN)
    write(root / "reports/report.html", "<html>pytest-html</html>")
    write(root / "reports/coverage/coverage.xml", COVERAGE_XML)
    write(root / "reports/coverage/html/index.html", "<html>coverage</html>")
    write(root / "logs/execution_20261215T100000Z.log", "old line\n")
    write(
        root / "logs/execution_20261215T110000Z.log", "new line\nx | WARNING | y\nx | ERROR | z\n"
    )
    write(root / "screenshots/Rick_Sanchez-1-20261215T110000Z.png", b"\x89PNG")
    write(root / "characters_introduction.txt", "Hi, I'm Rick.\n")
    return root


def by_id(tabs: list[site.Tab]) -> dict[str, site.Tab]:
    return {tab.tab_id: tab for tab in tabs}


def test_tabs_follow_the_artifact_layout_in_order(artifacts: Path) -> None:
    tabs = build_tabs(artifacts, RunInfo(), NOW)

    assert [tab.tab_id for tab in tabs] == TAB_IDS


def test_each_tab_counts_the_artifacts_it_shows(artifacts: Path) -> None:
    tabs = by_id(build_tabs(artifacts, RunInfo(), NOW))

    assert tabs["reports"].count == 2
    assert tabs["coverage"].count == 2
    assert tabs["logs"].count == 2
    assert tabs["screenshots"].count == 1
    assert tabs["introductions"].count == 1


def test_reports_and_coverage_are_embedded_from_the_site_copy(artifacts: Path) -> None:
    tabs = by_id(build_tabs(artifacts, RunInfo(), NOW))

    assert 'src="artifacts/reports/report.html"' in tabs["reports"].body
    assert 'src="artifacts/reports/coverage/html/index.html"' in tabs["coverage"].body
    assert 'href="artifacts/reports/junit.xml"' in tabs["reports"].body


CASES_JSON = (
    '{"cases": ['
    '{"id": "tests/api/t.py::test_a", "type": "API", "category": "negative", "name": "A <b>",'
    ' "summary": "Does A", "outcome": "failed", "duration": 0.5, "failure": "boom",'
    ' "logs": ["----- Captured log call -----\\nSTEP: Ask <x>"],'
    ' "steps": [{"title": "Ask", "outcome": "failed", "error": "boom",'
    ' "checks": [{"description": "It is 42", "outcome": "failed", "actual": "41"}]}]},'
    '{"id": "tests/ui/t.py::test_u", "type": "UI", "category": "sanity", "name": "U",'
    ' "summary": "", "outcome": "passed", "duration": 1, "failure": "", "steps": []}'
    "]}"
)


def test_reports_tab_has_api_ui_and_unit_sub_tabs(artifacts: Path) -> None:
    write(artifacts / "reports/test_cases.json", CASES_JSON)

    body = by_id(build_tabs(artifacts, RunInfo(), NOW))["reports"].body

    for kind in ("API", "UI", "Unit"):
        assert f'data-target="cases-{kind.lower()}"' in body
    assert "1 failed" in body
    assert "No Unit tests were run." in body
    assert "It is 42" in body
    assert "(seen: 41)" in body
    assert "A &lt;b&gt;" in body
    assert "<iframe" not in body
    for label in ("API TESTS", "UI TESTS", "UNIT TESTS"):
        assert label in body
    assert "Technical log" in body
    assert "STEP: Ask &lt;x&gt;" in body
    assert "Show all details" in body
    assert "Hide all details" in body


def test_reports_tab_falls_back_to_the_pytest_html_report_without_case_records(
    artifacts: Path,
) -> None:
    write(artifacts / "reports/test_cases.json", "{not json")

    body = by_id(build_tabs(artifacts, RunInfo(), NOW))["reports"].body

    assert 'src="artifacts/reports/report.html"' in body
    assert "subtab" not in body


def test_page_credits_the_author_in_header_and_footer() -> None:
    page = render_page([Tab("a", "A", 1, "x")], "Title", "Sub")

    assert page.count("Dvir Levy") == 2
    assert "Developed by" in page
    assert ">DL<" in page


def test_page_has_an_inline_favicon_and_makes_no_external_request() -> None:
    page = render_page([Tab("a", "A", 1, "x")], "Title", "Sub")

    assert '<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,' in page
    assert "http://" not in page.replace("http://www.w3.org", "").replace("%3A//www.w3.org", "")


def test_newest_log_is_listed_first_and_open(artifacts: Path) -> None:
    body = by_id(build_tabs(artifacts, RunInfo(), NOW))["logs"].body

    assert body.index("110000Z") < body.index("100000Z")
    assert body.count("<details open>") == 1


def test_log_levels_are_highlighted(artifacts: Path) -> None:
    body = by_id(build_tabs(artifacts, RunInfo(), NOW))["logs"].body

    assert 'class="lvl-warn"' in body
    assert 'class="lvl-error"' in body


def test_log_content_is_html_escaped(artifacts: Path) -> None:
    write(artifacts / "logs/execution_20261215T120000Z.log", "<script>alert(1)</script>\n")

    body = by_id(build_tabs(artifacts, RunInfo(), NOW))["logs"].body

    assert "<script>alert(1)</script>" not in body
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in body


def test_introductions_are_html_escaped(artifacts: Path) -> None:
    write(artifacts / "characters_introduction.txt", "<img src=x onerror=alert(1)>")

    body = by_id(build_tabs(artifacts, RunInfo(), NOW))["introductions"].body

    assert "<img src=x" not in body
    assert "&lt;img src=x" in body


def test_oversized_log_is_linked_not_inlined(
    artifacts: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(site, "MAX_INLINE_LOG_BYTES", 5)

    body = by_id(build_tabs(artifacts, RunInfo(), NOW))["logs"].body

    assert "Too large to show inline" in body
    assert "new line" not in body
    assert 'href="artifacts/logs/execution_20261215T110000Z.log"' in body


def test_screenshot_filename_is_escaped_and_url_encoded(artifacts: Path) -> None:
    write(artifacts / "screenshots/a b&c-1-20261215T110000Z.png", b"\x89PNG")

    body = by_id(build_tabs(artifacts, RunInfo(), NOW))["screenshots"].body

    assert "a%20b%26c-1-20261215T110000Z.png" in body
    assert 'alt="a b&amp;c-1-20261215T110000Z.png"' in body


class TestVerdict:
    def test_green_run_is_reported_as_passed(self, artifacts: Path) -> None:
        body = by_id(build_tabs(artifacts, RunInfo(pytest_exit_code="0"), NOW))["overview"].body

        assert "TESTS PASSED" in body
        assert "<b>3</b><span>Tests</span>" in body
        assert "<b>100.0%</b><span>Pass rate</span>" in body

    def test_coverage_percentage_combines_lines_and_branches(self, artifacts: Path) -> None:
        body = by_id(build_tabs(artifacts, RunInfo(), NOW))["overview"].body

        assert "<b>88.0%</b><span>Coverage</span>" in body

    def test_failed_run_names_the_failing_test_and_escapes_its_message(
        self, artifacts: Path
    ) -> None:
        write(artifacts / "reports/junit.xml", JUNIT_RED)

        body = by_id(build_tabs(artifacts, RunInfo(pytest_exit_code="1"), NOW))["overview"].body

        assert "TESTS FAILED" in body
        assert "t.a::broken" in body
        assert "boom &lt;b&gt;x" in body
        assert "<b>x" not in body

    def test_nonzero_exit_code_is_never_shown_as_green(self, artifacts: Path) -> None:
        body = by_id(build_tabs(artifacts, RunInfo(pytest_exit_code="5"), NOW))["overview"].body

        assert "TESTS PASSED" not in body
        assert "RUN NOT HEALTHY" in body

    def test_missing_report_is_unknown_not_green(self, artifacts: Path) -> None:
        (artifacts / "reports/junit.xml").unlink()

        body = by_id(build_tabs(artifacts, RunInfo(), NOW))["overview"].body

        assert "NO RESULTS" in body
        assert "TESTS PASSED" not in body

    def test_corrupt_report_is_unknown_not_green(self, artifacts: Path) -> None:
        write(artifacts / "reports/junit.xml", "<not xml")

        body = by_id(build_tabs(artifacts, RunInfo(), NOW))["overview"].body

        assert "NO RESULTS" in body


def test_run_metadata_is_shown_with_links() -> None:
    env = {
        "GITHUB_SERVER_URL": "https://github.com",
        "GITHUB_REPOSITORY": "owner/repo",
        "GITHUB_SHA": "a" * 40,
        "GITHUB_RUN_ID": "42",
        "GITHUB_REF_NAME": "main",
        "GITHUB_EVENT_NAME": "push",
    }

    info = RunInfo.from_env(env, "0")

    assert info.run_url == "https://github.com/owner/repo/actions/runs/42"
    assert info.commit_url == f"https://github.com/owner/repo/commit/{'a' * 40}"
    assert (info.branch, info.event, info.pytest_exit_code) == ("main", "push", "0")


def test_run_info_is_empty_outside_github() -> None:
    info = RunInfo.from_env({})

    assert info.run_url == ""
    assert info.commit_url == ""


def test_missing_artifacts_directory_still_builds_every_tab(tmp_path: Path) -> None:
    tabs = build_tabs(tmp_path / "does-not-exist", RunInfo(), NOW)

    assert [tab.tab_id for tab in tabs] == TAB_IDS
    assert [tab.count for tab in tabs[1:]] == [0, 0, 0, 0, 0]
    assert "NO RESULTS" in tabs[0].body
    assert "were produced" in tabs[3].body


class TestBuildSite:
    def test_writes_index_nojekyll_and_a_copy_of_the_artifacts(
        self, artifacts: Path, tmp_path: Path
    ) -> None:
        out = tmp_path / "site"

        index = build_site(artifacts, out, RunInfo(), now=NOW)

        assert index == out / "index.html"
        assert (out / ".nojekyll").is_file()
        assert (out / "artifacts/reports/junit.xml").read_text() == JUNIT_GREEN
        assert (out / "artifacts/screenshots/Rick_Sanchez-1-20261215T110000Z.png").is_file()

    def test_page_has_an_accessible_tab_for_every_artifact_group(
        self, artifacts: Path, tmp_path: Path
    ) -> None:
        page = build_site(artifacts, tmp_path / "site", RunInfo(), now=NOW).read_text()

        assert page.startswith("<!DOCTYPE html>")
        for tab_id in TAB_IDS:
            assert f'id="tab-{tab_id}"' in page
            assert f'aria-controls="panel-{tab_id}"' in page
            assert f'id="panel-{tab_id}"' in page
        assert page.count('role="tab"') == len(TAB_IDS)

    def test_page_makes_no_external_requests(self, artifacts: Path, tmp_path: Path) -> None:
        page = build_site(artifacts, tmp_path / "site", RunInfo(), now=NOW).read_text()

        assert not re.findall(r'(?:src|href)="https?://', page.replace("https://github.com", ""))

    def test_symlinks_are_not_copied(self, artifacts: Path, tmp_path: Path) -> None:
        secret = write(tmp_path / "outside.txt", "do not publish")
        (artifacts / "logs/link.log").symlink_to(secret)
        out = tmp_path / "site"

        page = build_site(artifacts, out, RunInfo(), now=NOW).read_text()

        assert not (out / "artifacts/logs/link.log").exists()
        assert "do not publish" not in page

    def test_missing_artifacts_still_produce_a_site(self, tmp_path: Path) -> None:
        index = build_site(tmp_path / "nothing", tmp_path / "site", RunInfo(), now=NOW)

        assert index.is_file()
        assert "NO RESULTS" in index.read_text()

    def test_rebuilding_into_an_existing_site_directory_works(
        self, artifacts: Path, tmp_path: Path
    ) -> None:
        out = tmp_path / "site"
        build_site(artifacts, out, RunInfo(), now=NOW)

        index = build_site(artifacts, out, RunInfo(), now=NOW)

        assert index.is_file()


class TestCli:
    def test_builds_the_site_and_returns_zero(
        self, artifacts: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        out = tmp_path / "site"

        code = main(
            ["--artifacts", str(artifacts), "--output", str(out), "--pytest-exit-code", "1"],
            env={},
        )

        assert code == 0
        assert (out / "index.html").is_file()
        assert "Site written to" in capsys.readouterr().out
        assert "pytest exit code" in (out / "index.html").read_text()

    def test_failed_run_still_returns_zero_so_the_site_is_deployed(
        self, artifacts: Path, tmp_path: Path
    ) -> None:
        write(artifacts / "reports/junit.xml", JUNIT_RED)

        code = main(["--artifacts", str(artifacts), "--output", str(tmp_path / "s")], env={})

        assert code == 0
