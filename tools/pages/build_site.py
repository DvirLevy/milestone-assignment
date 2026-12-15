"""Build a static, tabbed GitHub Pages site from one run's ``artifacts/`` directory.

The tabs follow the artifact layout the test run produces:

    Overview       run metadata and the JUnit totals
    Reports        reports/junit.xml, reports/report.html
    Coverage       reports/coverage/{coverage.xml,html/}
    Logs           logs/*.log
    Screenshots    screenshots/*.png
    Introductions  characters_introduction.txt

The site is built even when the run failed or produced nothing: a missing artifact is shown as
"not produced" instead of failing the build, because publishing after a red run is the point.
Every artifact is copied under ``artifacts/`` in the site, so it can also be opened raw.

Standard library only, so it runs on a bare CI runner.
"""

import argparse
import html
import json
import os
import shutil
import sys
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from tools.quality_gate import JunitTotals, ReportError, parse_junit

EXIT_OK = 0

SITE_ARTIFACTS_DIR = "artifacts"
JUNIT = Path("reports/junit.xml")
HTML_REPORT = Path("reports/report.html")
TEST_CASES = Path("reports/test_cases.json")
CASE_TYPES = ("API", "UI", "Unit")
COVERAGE_XML = Path("reports/coverage/coverage.xml")
COVERAGE_HTML_INDEX = Path("reports/coverage/html/index.html")
LOGS_DIR = Path("logs")
SCREENSHOTS_DIR = Path("screenshots")
INTRODUCTIONS = Path("characters_introduction.txt")

MAX_INLINE_LOG_BYTES = 1_000_000
MAX_FAILURES_LISTED = 50
PASS_EXIT_CODE = "0"
AUTHOR = "Dvir Levy"
# Blue rounded diamond, inlined as a data URI so the page makes no external request.
FAVICON_SVG = (
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'>"
    "<rect x='17.5' y='17.5' width='65' height='65' rx='3.5' fill='#0095da' "
    "transform='rotate(45 50 50)'/></svg>"
)
FAVICON_LINK = (
    f'<link rel="icon" type="image/svg+xml" href="data:image/svg+xml,{quote(FAVICON_SVG)}">'
)


@dataclass(frozen=True)
class RunInfo:
    """Where the artifacts came from. Every field is optional text shown on the Overview tab."""

    commit: str = ""
    branch: str = ""
    event: str = ""
    run_id: str = ""
    run_url: str = ""
    commit_url: str = ""
    pytest_exit_code: str = ""

    @classmethod
    def from_env(cls, env: Mapping[str, str], pytest_exit_code: str = "") -> "RunInfo":
        """Read the standard GitHub Actions variables (all absent when run locally)."""
        server = env.get("GITHUB_SERVER_URL", "")
        repo = env.get("GITHUB_REPOSITORY", "")
        commit = env.get("GITHUB_SHA", "")
        run_id = env.get("GITHUB_RUN_ID", "")
        base = f"{server}/{repo}" if server and repo else ""
        return cls(
            commit=commit,
            branch=env.get("GITHUB_REF_NAME", ""),
            event=env.get("GITHUB_EVENT_NAME", ""),
            run_id=run_id,
            run_url=f"{base}/actions/runs/{run_id}" if base and run_id else "",
            commit_url=f"{base}/commit/{commit}" if base and commit else "",
            pytest_exit_code=pytest_exit_code,
        )


@dataclass(frozen=True)
class FailedCase:
    """One failed or errored test taken from the JUnit report."""

    name: str
    kind: str
    message: str


@dataclass(frozen=True)
class Tab:
    """One tab: ``count`` is how many artifacts it shows (0 means nothing was produced)."""

    tab_id: str
    label: str
    count: int
    body: str


def _e(text: object) -> str:
    return html.escape(str(text), quote=True)


def _site_url(relative: Path) -> str:
    """URL of an artifact inside the site, percent-encoded."""
    return quote(f"{SITE_ARTIFACTS_DIR}/{relative.as_posix()}")


def read_failures(junit_path: Path) -> list[FailedCase]:
    """List failed and errored test cases, or nothing if the report is unreadable."""
    try:
        root = ET.parse(junit_path).getroot()
    except (ET.ParseError, OSError):
        return []
    failures: list[FailedCase] = []
    for case in root.iter("testcase"):
        for kind in ("failure", "error"):
            node = case.find(kind)
            if node is not None:
                name = f"{case.get('classname', '')}::{case.get('name', '')}".strip(":")
                message = (node.get("message") or "").strip().splitlines()
                failures.append(FailedCase(name, kind, message[0] if message else ""))
    return failures


def read_coverage_percent(coverage_xml: Path) -> float | None:
    """Line plus branch coverage, the same figure pytest-cov prints as TOTAL."""
    try:
        root = ET.parse(coverage_xml).getroot()
        covered = int(root.attrib["lines-covered"]) + int(root.attrib.get("branches-covered", 0))
        valid = int(root.attrib["lines-valid"]) + int(root.attrib.get("branches-valid", 0))
    except (ET.ParseError, OSError, KeyError, ValueError):
        return None
    return 100.0 * covered / valid if valid else None


def run_verdict(totals: JunitTotals | None, pytest_exit_code: str) -> tuple[str, str]:
    """Return (css class, text). Anything not clearly green is not shown as green."""
    if totals is None:
        return "unknown", "NO RESULTS: the JUnit report is missing or unreadable"
    exit_ok = pytest_exit_code in ("", PASS_EXIT_CODE)
    if totals.failures or totals.errors:
        return "fail", "TESTS FAILED"
    if totals.executed == 0 or not exit_ok:
        return "fail", f"RUN NOT HEALTHY (pytest exit code {pytest_exit_code or '?'})"
    return "pass", "TESTS PASSED"


def load_totals(junit_path: Path) -> JunitTotals | None:
    try:
        return parse_junit(junit_path)
    except ReportError:
        return None


def overview_metrics(totals: JunitTotals, coverage: float | None) -> list[tuple[str, str]]:
    """The label/value pairs of the Overview tiles (shared with the notification email)."""
    rate = 100.0 * totals.passed / totals.executed if totals.executed else 0.0
    cells = [
        ("Tests", str(totals.tests)),
        ("Passed", str(totals.passed)),
        ("Failed", str(totals.failures)),
        ("Errors", str(totals.errors)),
        ("Skipped", str(totals.skipped)),
        ("Pass rate", f"{rate:.1f}%"),
    ]
    if coverage is not None:
        cells.append(("Coverage", f"{coverage:.1f}%"))
    return cells


def _empty(message: str) -> str:
    return f'<p class="empty">{_e(message)}</p>'


def _link(relative: Path, label: str) -> str:
    return f'<a href="{_site_url(relative)}">{_e(label)}</a>'


def _overview_tab(root: Path, info: RunInfo, now: datetime) -> Tab:
    totals = load_totals(root / JUNIT)
    css, text = run_verdict(totals, info.pytest_exit_code)
    parts = [f'<div class="verdict {css}">{_e(text)}</div>']

    if totals is not None:
        cells = overview_metrics(totals, read_coverage_percent(root / COVERAGE_XML))
        parts.append('<div class="metrics">')
        parts.extend(f"<div><b>{_e(v)}</b><span>{_e(k)}</span></div>" for k, v in cells)
        parts.append("</div>")

    failures = read_failures(root / JUNIT) if totals is not None else []
    if failures:
        parts.append(f'<h3>Failed tests ({len(failures)})</h3><ul class="failures">')
        for case in failures[:MAX_FAILURES_LISTED]:
            parts.append(
                f"<li><code>{_e(case.name)}</code> ({_e(case.kind)}): {_e(case.message)}</li>"
            )
        if len(failures) > MAX_FAILURES_LISTED:
            parts.append(
                f"<li>... and {len(failures) - MAX_FAILURES_LISTED} more (see Reports)</li>"
            )
        parts.append("</ul>")

    rows: list[tuple[str, str]] = []
    if info.commit:
        short = _e(info.commit[:12])
        rows.append(
            ("Commit", f'<a href="{_e(info.commit_url)}">{short}</a>' if info.commit_url else short)
        )
    if info.branch:
        rows.append(("Ref", _e(info.branch)))
    if info.event:
        rows.append(("Trigger", _e(info.event)))
    if info.run_id:
        run = _e(info.run_id)
        rows.append(
            ("Workflow run", f'<a href="{_e(info.run_url)}">{run}</a>' if info.run_url else run)
        )
    if info.pytest_exit_code:
        rows.append(("pytest exit code", _e(info.pytest_exit_code)))
    rows.append(("Generated (UTC)", _e(now.strftime("%Y-%m-%d %H:%M:%S"))))
    parts.append('<table class="meta">')
    parts.extend(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in rows)
    parts.append("</table>")
    parts.append(
        '<p class="note">Published after every run, including failed ones. This page reports the '
        "outcome of one run; the pipeline's own quality gate is the authority on pass or fail.</p>"
    )
    return Tab("overview", "Overview", 1, "\n".join(parts))


def _read_cases(path: Path) -> list[dict[str, Any]] | None:
    """The per-test records written by the test run, or None when absent or unusable."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        cases = data["cases"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(cases, list) or not all(isinstance(case, dict) for case in cases):
        return None
    return cases


def _step_html(step: Mapping[str, Any]) -> str:
    outcome = "failed" if step.get("outcome") == "failed" else "passed"
    mark = "&#10008;" if outcome == "failed" else "&#10004;"
    parts = [f'<li class="st {outcome}"><span>{mark}</span> {_e(step.get("title", ""))}']
    checks = step.get("checks") or []
    if checks:
        parts.append('<ul class="ck">')
        for check in checks:
            ok = "failed" if check.get("outcome") == "failed" else "passed"
            seen = f" <em>(seen: {_e(check['actual'])})</em>" if check.get("actual") else ""
            mark = "&#10008;" if ok == "failed" else "&#10004;"
            parts.append(f'<li class="{ok}">{mark} {_e(check.get("description", ""))}{seen}</li>')
        parts.append("</ul>")
    if step.get("error"):
        parts.append(f'<div class="problem">Problem: {_e(step["error"])}</div>')
    parts.append("</li>")
    return "".join(parts)


def _case_html(case: Mapping[str, Any]) -> str:
    outcome = str(case.get("outcome", "passed"))
    category = str(case.get("category", ""))
    badge = (
        f'<span class="badge {_e(category)}">{_e(category.capitalize())}</span>' if category else ""
    )
    steps = case.get("steps") or []
    steps_html = (
        '<details class="case-steps" open><summary>Steps</summary>'
        f'<ol class="steps">{"".join(_step_html(s) for s in steps)}</ol></details>'
        if steps
        else ""
    )
    summary = (
        f'<div class="case-summary">{_e(case["summary"])}</div>' if case.get("summary") else ""
    )
    failure = f'<div class="problem">{_e(case["failure"])}</div>' if case.get("failure") else ""
    logs = case.get("logs") or []
    log_html = (
        '<details class="case-log"><summary>Technical log</summary>'
        f"<pre>{_e(chr(10).join(str(part) for part in logs))}</pre></details>"
        if logs
        else ""
    )
    seconds = float(case.get("duration", 0) or 0)
    return (
        f'<article class="case {_e(outcome)}"><header><span class="result {_e(outcome)}">'
        f"{_e(outcome.capitalize())}</span>{badge}<h3>{_e(case.get('name', ''))}</h3>"
        f'<span class="dur">{seconds:.2f}s</span></header>{summary}{steps_html}{failure}{log_html}'
        f'<div class="case-id">{_e(case.get("id", ""))}</div></article>'
    )


def _cases_sections(cases: Sequence[Mapping[str, Any]]) -> str:
    """Sub-tabs (API / UI / Unit) with every test of that type."""
    buttons, panels = [], []
    for index, kind in enumerate(CASE_TYPES):
        group = [case for case in cases if case.get("type") == kind]
        failed = sum(1 for case in group if case.get("outcome") in ("failed", "error"))
        state = f"{failed} failed" if failed else "all passed"
        selected = "true" if index == 0 else "false"
        buttons.append(
            f'<button type="button" class="subtab" aria-pressed="{selected}" '
            f'data-target="cases-{kind.lower()}">{kind.upper()} TESTS '
            f'<span class="count">{len(group)}</span>'
            f"</button>"
        )
        body = "".join(_case_html(case) for case in group) or _empty(f"No {kind} tests were run.")
        hidden = "" if index == 0 else " hidden"
        panels.append(
            f'<div class="subpanel" id="cases-{kind.lower()}"{hidden}>'
            f'<p class="note">{len(group)} tests, {state}.</p>{body}</div>'
        )
    toolbar = (
        '<p class="toolbar"><a href="#" class="expand-all">Show all details</a> / '
        '<a href="#" class="collapse-all">Hide all details</a></p>'
    )
    return f'<div class="subtabs">{"".join(buttons)}</div>{toolbar}{"".join(panels)}'


def _report_tab(root: Path) -> Tab:
    links = [_link(rel, rel.name) for rel in (JUNIT, HTML_REPORT) if (root / rel).is_file()]
    if not links:
        return Tab("reports", "Reports", 0, _empty("No test reports were produced."))
    cases = _read_cases(root / TEST_CASES) if (root / TEST_CASES).is_file() else None
    if cases is not None:
        links.append(_link(TEST_CASES, TEST_CASES.name))
    body = [f'<p class="raw">Raw files: {" | ".join(links)}</p>']
    if cases:
        body.append(_cases_sections(cases))
    elif (root / HTML_REPORT).is_file():
        body.append(
            f'<iframe title="pytest-html report" src="{_site_url(HTML_REPORT)}" '
            'loading="lazy"></iframe>'
        )
    return Tab("reports", "Reports", len(links) - (cases is not None), "\n".join(body))


def _coverage_tab(root: Path) -> Tab:
    links = [
        _link(rel, label)
        for rel, label in ((COVERAGE_XML, "coverage.xml"), (COVERAGE_HTML_INDEX, "html index"))
        if (root / rel).is_file()
    ]
    if not links:
        return Tab("coverage", "Coverage", 0, _empty("No coverage report was produced."))
    body = [f'<p class="raw">Raw files: {" | ".join(links)}</p>']
    if (root / COVERAGE_HTML_INDEX).is_file():
        body.append(
            f'<iframe title="coverage report" src="{_site_url(COVERAGE_HTML_INDEX)}" '
            'loading="lazy"></iframe>'
        )
    return Tab("coverage", "Coverage", len(links), "\n".join(body))


def _log_line(line: str) -> str:
    text = _e(line)
    for level, css in (
        (" | ERROR", "lvl-error"),
        (" | CRITICAL", "lvl-error"),
        (" | WARNING", "lvl-warn"),
    ):
        if level in line:
            return f'<span class="{css}">{text}</span>'
    return text


def _logs_tab(root: Path) -> Tab:
    files = (
        sorted((root / LOGS_DIR).glob("*.log"), reverse=True) if (root / LOGS_DIR).is_dir() else []
    )
    files = [path for path in files if path.is_file() and not path.is_symlink()]
    if not files:
        return Tab("logs", "Logs", 0, _empty("No execution logs were produced."))
    blocks: list[str] = []
    for index, path in enumerate(files):
        relative = LOGS_DIR / path.name
        size = path.stat().st_size
        head = f"{_e(path.name)} ({size / 1024:.1f} KiB) {_link(relative, 'raw')}"
        if size > MAX_INLINE_LOG_BYTES:
            blocks.append(
                f"<details><summary>{head}</summary>"
                f"{_empty('Too large to show inline; open the raw file.')}</details>"
            )
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        lines = "\n".join(_log_line(line) for line in text.splitlines())
        opened = " open" if index == 0 else ""
        blocks.append(
            f'<details{opened}><summary>{head}</summary><pre class="log">{lines}</pre></details>'
        )
    return Tab("logs", "Logs", len(files), "\n".join(blocks))


def _screenshots_tab(root: Path) -> Tab:
    directory = root / SCREENSHOTS_DIR
    files = (
        sorted(p for p in directory.glob("*.png") if p.is_file() and not p.is_symlink())
        if directory.is_dir()
        else []
    )
    if not files:
        return Tab(
            "screenshots",
            "Screenshots",
            0,
            _empty("No screenshots were produced (the UI test saves one element screenshot)."),
        )
    figures = []
    for path in files:
        url = _site_url(SCREENSHOTS_DIR / path.name)
        figures.append(
            f'<figure><a href="{url}"><img src="{url}" alt="{_e(path.name)}" loading="lazy"></a>'
            f"<figcaption>{_e(path.name)}</figcaption></figure>"
        )
    return Tab(
        "screenshots", "Screenshots", len(files), f'<div class="gallery">{"".join(figures)}</div>'
    )


def _introductions_tab(root: Path) -> Tab:
    path = root / INTRODUCTIONS
    if not path.is_file() or path.is_symlink():
        return Tab(
            "introductions",
            "Introductions",
            0,
            _empty("characters_introduction.txt was not produced."),
        )
    text = path.read_text(encoding="utf-8", errors="replace")
    raw = _link(INTRODUCTIONS, INTRODUCTIONS.name)
    body = f'<p class="raw">Raw file: {raw}</p><pre>{_e(text)}</pre>'
    return Tab("introductions", "Introductions", 1, body)


def build_tabs(root: Path, info: RunInfo, now: datetime) -> list[Tab]:
    """All tabs, in display order. ``root`` is the artifacts directory (it may not exist)."""
    return [
        _overview_tab(root, info, now),
        _report_tab(root),
        _coverage_tab(root),
        _logs_tab(root),
        _screenshots_tab(root),
        _introductions_tab(root),
    ]


_STYLE = """
:root{--mds-white:#fff;--mds-light-gray:#f7f7f7;--mds-misty-gray:#eceef0;
--mds-medium-gray:#ced3d7;--mds-granite-gray:#7c8b95;--mds-dark-gray:#252829;
--mds-sky-blue:#d4edfc;--mds-milestone-blue:#0099da;--mds-cobalt-blue:#0c62ad;
--mds-dark-blue:#023852;--mds-midnight-blue:#081927;--mds-midnight-light:#1c2b38;
--mds-success:#2caa57;--mds-error:#e52343;--mds-warn:#8a6d00;
--pass-bg:#1f7a40;--shadow-sm:0 1px 2px 0 rgba(2,56,82,.25);
--shadow-md:0 2px 12px 0 rgba(2,56,82,.25);
--font:"Bricolage Grotesque","Segoe UI","Helvetica Neue","Noto Sans","Liberation Sans",sans-serif}
*{box-sizing:border-box}
body{margin:0;font:16px/1.5 var(--font);color:var(--mds-dark-gray);background:var(--mds-light-gray)}
a{color:var(--mds-cobalt-blue)}a:hover{color:var(--mds-milestone-blue)}
header{padding:32px 40px 28px;background:var(--mds-midnight-blue);color:var(--mds-white)}
.site-head{display:flex;align-items:center;justify-content:space-between;gap:24px;flex-wrap:wrap}
.author{display:flex;align-items:center;gap:12px;padding:8px 18px 8px 8px;border-radius:999px;
background:var(--mds-midnight-light);border:1px solid rgba(0,153,218,.45);
box-shadow:0 0 0 1px rgba(0,153,218,.08),0 4px 18px rgba(0,153,218,.18)}
.author .mono{width:42px;height:42px;border-radius:50%;display:grid;place-items:center;
font-weight:800;letter-spacing:.02em;color:var(--mds-white);
background:linear-gradient(135deg,var(--mds-milestone-blue),var(--mds-cobalt-blue))}
.author small{display:block;font-size:11px;letter-spacing:.14em;text-transform:uppercase;
color:var(--mds-medium-gray)}
.author strong{display:block;font-size:17px;line-height:1.2;color:var(--mds-white)}
footer.credit{margin:8px auto 40px;max-width:1200px;text-align:center;color:var(--mds-granite-gray);
font-size:13px}
footer.credit strong{color:var(--mds-cobalt-blue);font-weight:700}
header h1{margin:0;font-size:28px;font-weight:700;letter-spacing:-.01em}
header p{margin:6px 0 0;color:var(--mds-medium-gray)}
nav{background:var(--mds-midnight-blue);border-top:1px solid var(--mds-midnight-light)}
[role=tablist]{display:flex;gap:4px;padding:0 32px;overflow-x:auto}
[role=tab]{border:0;background:none;padding:14px 16px;font:inherit;font-weight:500;
cursor:pointer;color:var(--mds-medium-gray);border-bottom:3px solid transparent;
white-space:nowrap;transition:color .15s}
[role=tab]:hover{color:var(--mds-white)}
[role=tab][aria-selected=true]{color:var(--mds-white);border-bottom-color:var(--mds-milestone-blue);
font-weight:700}
[role=tab]:focus-visible{outline:2px solid var(--mds-milestone-blue);outline-offset:-2px}
[role=tab] .count{margin-left:8px;padding:1px 8px;border-radius:999px;
background:var(--mds-midnight-light);color:var(--mds-sky-blue);font-size:12px}
[role=tab][aria-selected=true] .count{background:var(--mds-milestone-blue);color:var(--mds-white)}
[role=tab] .count.zero{background:none;border:1px dashed var(--mds-granite-gray);
color:var(--mds-granite-gray)}
main{max-width:1200px;margin:0 auto}
[role=tabpanel]{margin:24px 32px;padding:24px;background:var(--mds-white);
border-radius:8px;box-shadow:var(--shadow-sm)}
[role=tabpanel][hidden]{display:none}
h2,h3{color:var(--mds-midnight-blue);letter-spacing:-.01em}
.verdict{display:inline-block;padding:10px 20px;border-radius:6px;color:var(--mds-white);
font-weight:700;letter-spacing:.02em}
.verdict.pass{background:var(--pass-bg)}.verdict.fail{background:var(--mds-error)}
.verdict.unknown{background:var(--mds-granite-gray);color:var(--mds-midnight-blue)}
.metrics{display:flex;flex-wrap:wrap;gap:16px;margin:20px 0}
.metrics div{background:var(--mds-light-gray);border-left:4px solid var(--mds-milestone-blue);
border-radius:6px;padding:12px 20px;min-width:120px}
.metrics b{display:block;font-size:28px;color:var(--mds-cobalt-blue);line-height:1.2}
.metrics span{color:var(--mds-granite-gray);font-size:13px;text-transform:uppercase;
letter-spacing:.04em}
.subtabs{display:flex;gap:8px;margin:16px 0}
.subtab{border:1px solid var(--mds-medium-gray);background:var(--mds-white);border-radius:999px;
padding:6px 18px;font:inherit;font-weight:600;cursor:pointer;color:var(--mds-dark-gray)}
.subtab[aria-pressed=true]{background:var(--mds-cobalt-blue);border-color:var(--mds-cobalt-blue);
color:var(--mds-white)}
.subtab .count{margin-left:6px;opacity:.8}
.subpanel[hidden]{display:none}
.toolbar{margin:0 0 12px;text-align:right;font-size:14px}
.case-steps,.case-log{border:0;padding:0;margin:0}
.case-log pre{max-height:40vh;font-size:12px}
.case-steps summary{padding:2px 0;font-size:13px;font-weight:600;color:var(--mds-granite-gray)}
.case{border:1px solid var(--mds-misty-gray);border-left:5px solid var(--mds-success);
border-radius:6px;padding:12px 16px;margin:0 0 12px}
.case.failed,.case.error{border-left-color:var(--mds-error)}
.case header{display:flex;align-items:center;gap:10px;padding:0;background:none;color:inherit}
.case h3{margin:0;font-size:17px;flex:1}
.case .dur{color:var(--mds-granite-gray);font-size:13px}
.result{font-weight:700;color:var(--mds-success)}
.result.failed,.result.error{color:var(--mds-error)}
.badge{padding:1px 10px;border-radius:999px;font-size:12px;font-weight:700;color:#fff;
background:var(--mds-granite-gray)}
.badge.sanity{background:#00838f}.badge.functional{background:#ef6c00}
.badge.negative{background:#c62828}
.case-summary{margin:6px 0;color:var(--mds-dark-gray)}
.steps,.ck{margin:6px 0;padding-left:22px;list-style:none}
.steps li,.ck li{margin:3px 0}
.st>span,.ck .passed{color:var(--mds-success)}
.st.failed>span,.ck .failed,.problem{color:var(--mds-error)}
.ck{font-size:14px}.ck em{color:var(--mds-granite-gray);overflow-wrap:anywhere}
.case-id{margin-top:8px;font:12px ui-monospace,Menlo,Consolas,monospace;
color:var(--mds-granite-gray)}
table.meta{border-collapse:collapse}
table.meta th{text-align:left;padding:6px 24px 6px 0;color:var(--mds-granite-gray);
font-weight:500}
.note,.empty,.raw{color:var(--mds-granite-gray)}
iframe{width:100%;height:75vh;border:1px solid var(--mds-medium-gray);border-radius:6px;
background:var(--mds-white)}
pre{background:var(--mds-midnight-blue);color:var(--mds-misty-gray);border-radius:6px;
padding:14px;overflow:auto;max-height:70vh;font:13px/1.5 ui-monospace,Menlo,Consolas,monospace}
details{margin:0 0 12px;border:1px solid var(--mds-misty-gray);border-radius:6px;padding:0 12px}
summary{cursor:pointer;padding:10px 0;font-weight:500;color:var(--mds-cobalt-blue)}
.lvl-error{color:#ff7a8c;font-weight:700}.lvl-warn{color:#ffd24d}
.gallery{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:20px}
figure{margin:0;background:var(--mds-light-gray);border-radius:8px;padding:10px;
box-shadow:var(--shadow-sm)}
figure img{width:100%;border-radius:6px;display:block}
figcaption{font-size:12px;color:var(--mds-granite-gray);word-break:break-all;margin-top:6px}
.failures code{background:var(--mds-sky-blue);color:var(--mds-dark-blue);padding:1px 6px;
border-radius:4px}
@media (max-width:640px){header{padding:20px}[role=tablist]{padding:0 8px}
[role=tabpanel]{margin:12px 0;border-radius:0;padding:16px}}
"""

_SCRIPT = """
(function () {
  var tabs = Array.prototype.slice.call(document.querySelectorAll('[role=tab]'));
  function select(tab, focus) {
    tabs.forEach(function (t) {
      var on = t === tab;
      t.setAttribute('aria-selected', on);
      t.tabIndex = on ? 0 : -1;
      document.getElementById(t.getAttribute('aria-controls')).hidden = !on;
    });
    if (focus) { tab.focus(); }
    history.replaceState(null, '', '#' + tab.id.replace('tab-', ''));
  }
  tabs.forEach(function (tab, i) {
    tab.addEventListener('click', function () { select(tab, false); });
    tab.addEventListener('keydown', function (e) {
      var next = {ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: tabs.length - 1}[e.key];
      if (next !== undefined) {
        e.preventDefault();
        select(tabs[(next + tabs.length) % tabs.length], true);
      }
    });
  });
  function fromHash() {
    var wanted = document.getElementById('tab-' + location.hash.slice(1));
    select(wanted || tabs[0], false);
  }
  Array.prototype.forEach.call(document.querySelectorAll('.subtab'), function (button) {
    button.addEventListener('click', function () {
      var scope = button.parentNode.parentNode;
      Array.prototype.forEach.call(scope.querySelectorAll('.subtab'), function (other) {
        var on = other === button;
        other.setAttribute('aria-pressed', on);
        scope.querySelector('#' + other.getAttribute('data-target')).hidden = !on;
      });
    });
  });
  function setAll(open) {
    Array.prototype.forEach.call(document.querySelectorAll('.subpanel:not([hidden]) details'),
      function (d) { d.open = open; });
  }
  Array.prototype.forEach.call(document.querySelectorAll('.expand-all,.collapse-all'),
    function (link) {
      link.addEventListener('click', function (e) {
        e.preventDefault();
        setAll(link.classList.contains('expand-all'));
      });
    });
  window.addEventListener('hashchange', fromHash);
  fromHash();
})();
"""


def author_initials() -> str:
    return "".join(word[0] for word in AUTHOR.split()[:2]).upper()


def render_page(tabs: Sequence[Tab], title: str, subtitle: str) -> str:
    """Assemble the single self-contained HTML page (no external requests)."""
    buttons = "".join(
        f'<button role="tab" id="tab-{t.tab_id}" aria-controls="panel-{t.tab_id}" '
        f'aria-selected="false" tabindex="-1">{_e(t.label)}'
        f'<span class="count{" zero" if not t.count else ""}">{t.count}</span></button>'
        for t in tabs
    )
    panels = "".join(
        f'<section role="tabpanel" id="panel-{t.tab_id}" aria-labelledby="tab-{t.tab_id}" hidden>'
        f"{t.body}</section>"
        for t in tabs
    )
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{_e(title)}</title>{FAVICON_LINK}<style>{_STYLE}</style></head><body>"
        '<header><div class="site-head">'
        f"<div><h1>{_e(title)}</h1><p>{_e(subtitle)}</p></div>"
        '<div class="author" title="Author">'
        f'<span class="mono" aria-hidden="true">{author_initials()}</span>'
        f"<span><small>Developed by</small><strong>{_e(AUTHOR)}</strong></span></div>"
        "</div></header>"
        f'<nav><div role="tablist" aria-label="Run artifacts">{buttons}</div></nav>'
        f"<main>{panels}</main>"
        f'<footer class="credit">Designed &amp; developed by <strong>{_e(AUTHOR)}</strong>'
        " &middot; BriefCam automation assignment</footer>"
        f"<script>{_SCRIPT}</script></body></html>\n"
    )


def _copy_artifacts(source: Path, destination: Path) -> None:
    """Copy regular files only: Pages rejects symlinks, and a link could point outside."""
    if not source.is_dir():
        return
    for path in source.rglob("*"):
        if path.is_symlink() or not path.is_file():
            continue
        target = destination / path.relative_to(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)


def build_site(
    artifacts: Path,
    output: Path,
    info: RunInfo,
    *,
    title: str = "Automation run artifacts",
    now: datetime | None = None,
) -> Path:
    """Write the site into ``output`` and return the path of its ``index.html``."""
    moment = now or datetime.now(UTC)
    output.mkdir(parents=True, exist_ok=True)
    _copy_artifacts(artifacts, output / SITE_ARTIFACTS_DIR)
    tabs = build_tabs(output / SITE_ARTIFACTS_DIR, info, moment)
    index = output / "index.html"
    index.write_text(
        render_page(tabs, title, "Logs, reports, coverage and more from one run"), encoding="utf-8"
    )
    (output / ".nojekyll").touch()
    return index


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m tools.pages.build_site",
        description="Build the tabbed GitHub Pages site from a run's artifacts directory.",
    )
    parser.add_argument("--artifacts", type=Path, default=Path("artifacts"))
    parser.add_argument("--output", type=Path, default=Path("site"))
    parser.add_argument("--title", default="Automation run artifacts")
    parser.add_argument(
        "--pytest-exit-code",
        default="",
        help="pytest's exit code for the run, shown on the Overview tab",
    )
    return parser


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    """CLI entry point. Missing artifacts still build a site, so failed runs are published."""
    args = build_parser().parse_args(argv)
    info = RunInfo.from_env(os.environ if env is None else env, args.pytest_exit_code)
    index = build_site(args.artifacts, args.output, info, title=args.title)
    print(f"Site written to {index}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
