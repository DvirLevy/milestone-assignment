"""Shared fixtures and hooks: settings, logging, HTTP client, browser lifecycle."""

import html
import json
import logging
import random
from collections.abc import Generator, Iterator
from pathlib import Path

import pytest
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.remote.webdriver import WebDriver

from briefcam_automation.api.http_client import HttpClient
from briefcam_automation.config import Settings, load_settings
from briefcam_automation.logging_config import configure_logging, install_process_logging_policy
from briefcam_automation.ui.browser_factory import BrowserFactory
from briefcam_automation.utils.screenshots import failure_screenshot_path, save_screenshot
from briefcam_automation.utils.steps import (
    StepRecorder,
    render_steps,
    start_recording,
    steps_to_data,
    stop_recording,
)

logger = logging.getLogger(__name__)

TESTS_DIR = Path(__file__).parent
TEST_LAYERS = ("unit", "api", "ui")
TYPE_LABELS = {"unit": "Unit", "api": "API", "ui": "UI"}
CATEGORIES = ("sanity", "functional", "negative")
PHASE_REPORT_KEY = pytest.StashKey[dict[str, pytest.TestReport]]()
STEPS_KEY = pytest.StashKey[StepRecorder]()
CASES_KEY = pytest.StashKey[dict[str, dict[str, object]]]()
CASES_FILE = "test_cases.json"
MAX_LOG_CHARS = 20_000
REPORT_STYLE = (
    "<style>"
    "table#results-table{width:100%;table-layout:auto}"
    "#results-table td,#results-table th{vertical-align:top}"
    "#results-table .col-result{width:5.5em;white-space:nowrap}"
    "#results-table .col-duration{width:6em;white-space:nowrap}"
    "#results-table .col-type{width:4.5em;white-space:nowrap}"
    ".badge{display:inline-block;padding:.1em .6em;border-radius:1em;font-size:.85em;"
    "font-weight:bold;color:#fff;background:#757575}"
    "#results-table .col-category{width:6em;white-space:nowrap}"
    ".badge.sanity{background:#00838f}.badge.functional{background:#ef6c00}"
    ".badge.negative{background:#c62828}"
    ".badge.api{background:#1565c0}.badge.ui{background:#6a1b9a}.badge.unit{background:#2e7d32}"
    "#results-table td.col-name{width:100%;white-space:normal;overflow-wrap:anywhere}"
    ".case-title{font-size:1.15em;font-weight:bold;color:#111}"
    ".case-summary{margin:.2em 0 .4em;color:#333}"
    ".case-id{margin-top:.5em;font:.8em monospace;color:#888}"
    ".scenario ol,.scenario ul{margin:.3em 0;padding-left:1.4em}"
    ".scenario li{margin:.2em 0;list-style:none;color:#222}"
    ".step.passed>span,.check.passed{color:#2e7d32}"
    ".step.failed>span,.check.failed,.step-error{color:#c62828}"
    ".checks{font-size:.95em;margin-left:.5em}.scenario em{color:#555}"
    "</style>"
)


def pytest_addoption(parser: pytest.Parser) -> None:
    """Register framework command-line options."""
    group = parser.getgroup("briefcam")
    group.addoption("--env", default=None, help="Target environment (dev, test).")
    group.addoption("--headed", action="store_true", help="Run the browser with a visible UI.")


def pytest_configure(config: pytest.Config) -> None:
    """Apply redaction, UTC timestamps and the execution id to all logging."""
    install_process_logging_policy()


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Mark every test with its layer (unit / api / ui) based on its directory."""
    for item in items:
        layer = _layer_of(item)
        if layer is not None:
            item.add_marker(getattr(pytest.mark, layer))


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_makereport(
    item: pytest.Item,
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    """Store each phase report so fixtures can detect failures during teardown."""
    report = yield
    item.stash.setdefault(PHASE_REPORT_KEY, {})[report.when] = report
    function = getattr(item, "function", None)
    report.friendly_name = _friendly_name(function) if function else item.name
    report.case_summary = _first_line(function)
    report.test_type = TYPE_LABELS.get(_layer_of(item) or "", "Other")
    report.test_category = next((c for c in CATEGORIES if item.get_closest_marker(c)), "")
    recorder = item.stash.get(STEPS_KEY, None)
    if report.when == "call":
        report.steps_html = render_steps(recorder.steps) if recorder else ""
    _record_case(item, report, recorder)
    return report


def _record_case(
    item: pytest.Item, report: pytest.TestReport, recorder: StepRecorder | None
) -> None:
    """Keep one record per test (all phases merged) for the site's API / UI / Unit tabs."""
    cases = item.config.stash.setdefault(CASES_KEY, {})
    case = cases.setdefault(
        item.nodeid,
        {
            "id": item.nodeid,
            "type": getattr(report, "test_type", "Other"),
            "category": getattr(report, "test_category", ""),
            "name": getattr(report, "friendly_name", item.name),
            "summary": getattr(report, "case_summary", ""),
            "outcome": "passed",
            "duration": 0.0,
            "steps": [],
            "failure": "",
            "logs": [],
        },
    )
    for title, content in report.sections:
        if not title.startswith("Captured log"):
            continue
        entry = f"----- {title} -----\n{content[:MAX_LOG_CHARS]}"
        if entry not in case["logs"]:  # later phases repeat the earlier ones
            case["logs"].append(entry)  # type: ignore[attr-defined]
    case["duration"] = float(case["duration"]) + report.duration  # type: ignore[arg-type]
    if report.when == "call" and recorder:
        case["steps"] = steps_to_data(recorder.steps)
    if report.failed:
        case["outcome"] = "failed" if report.when == "call" else "error"
        crash = getattr(report.longrepr, "reprcrash", None)
        case["failure"] = getattr(crash, "message", "") or str(report.longrepr)[-500:]
    elif report.skipped and case["outcome"] == "passed":
        case["outcome"] = "skipped"


def pytest_sessionfinish(session: pytest.Session) -> None:
    """Write the per-test records next to the HTML report; the Pages site reads this file."""
    html_path = session.config.getoption("htmlpath", default=None)
    cases = session.config.stash.get(CASES_KEY, None)
    if not html_path or not cases:
        return
    target = Path(html_path).parent / CASES_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"cases": list(cases.values())}, indent=1), encoding="utf-8")


def pytest_html_results_table_header(cells: list[str]) -> None:
    """One wide column per test (readable name, steps, technical id); drop the empty Links."""
    cells[1] = cells[1].replace(">Test<", ">Test and what it does<", 1) + REPORT_STYLE
    cells.insert(1, '<th class="sortable" data-column-type="testtype">Type</th>')
    cells.insert(2, '<th class="sortable" data-column-type="category">Category</th>')
    del cells[-1]


def pytest_html_results_table_row(report: pytest.TestReport, cells: list[str]) -> None:
    """Show a readable title, the plain-language steps, then the technical id in small print."""
    name = html.escape(getattr(report, "friendly_name", ""))
    summary = html.escape(getattr(report, "case_summary", ""))
    steps = getattr(report, "steps_html", "")
    parts = [f'<div class="case-title">{name}</div>']
    if summary:
        parts.append(f'<div class="case-summary">{summary}</div>')
    parts.append(steps)
    parts.append(f'<div class="case-id">{html.escape(report.nodeid)}</div>')
    cells[1] = f'<td class="col-name">{"".join(parts)}</td>'
    kind = getattr(report, "test_type", "Other")
    cells.insert(1, f'<td class="col-type"><span class="badge {kind.lower()}">{kind}</span></td>')
    category = getattr(report, "test_category", "")
    label = category.capitalize()
    badge = f'<span class="badge {category}">{label}</span>' if category else ""
    cells.insert(2, f'<td class="col-category">{badge}</td>')
    del cells[-1]


def pytest_html_results_summary(postfix: list[str]) -> None:
    """Credit line under the summary of the classic report."""
    postfix.append(
        '<p style="margin:.6em 0;color:#555">Developed by <strong>Dvir Levy</strong> '
        "&middot; BriefCam automation assignment</p>"
    )


def pytest_html_report_title(report: object) -> None:
    """Give the report a readable title."""
    report.title = "BriefCam automation: test report"  # type: ignore[attr-defined]


@pytest.fixture(autouse=True)
def _record_steps(request: pytest.FixtureRequest) -> Iterator[None]:
    """Record the plain-language steps of every test so the report can show them."""
    request.node.stash[STEPS_KEY] = start_recording()
    try:
        yield
    finally:
        stop_recording()


def _first_line(function: object) -> str:
    doc = getattr(function, "__doc__", None) or ""
    return doc.strip().splitlines()[0].strip() if doc.strip() else ""


@pytest.fixture(scope="session")
def settings(pytestconfig: pytest.Config) -> Settings:
    """Validated settings for the selected environment; also configures logging."""
    overrides = {"headless": False} if pytestconfig.getoption("headed") else {}
    loaded = load_settings(pytestconfig.getoption("env"), **overrides)
    configure_logging(
        loaded.log_level,
        loaded.logs_dir,
        execution_id=loaded.pipeline_run_id,
        console=False,
    )
    logger.info("Framework initialized for environment '%s'", loaded.env.value)
    return loaded


@pytest.fixture
def rng(settings: Settings) -> random.Random:
    """Seeded random generator. The seed is logged so a failing run can be reproduced."""
    seed = settings.random_seed
    if seed is None:
        seed = random.SystemRandom().randrange(2**32)
    logger.info("Random seed: %s", seed)
    return random.Random(seed)


@pytest.fixture(scope="session")
def http_client(settings: Settings) -> Iterator[HttpClient]:
    """One pooled HTTP session per test process."""
    client = HttpClient.from_settings(settings)
    try:
        yield client
    finally:
        client.close()


@pytest.fixture
def driver(settings: Settings, request: pytest.FixtureRequest) -> Iterator[WebDriver]:
    """A fresh browser per test; screenshot on failure; always quit."""
    web_driver = BrowserFactory(settings).create()
    try:
        yield web_driver
    finally:
        if _has_failed(request.node):
            _capture_failure_screenshot(web_driver, settings.screenshots_dir, request.node.nodeid)
        _quit(web_driver)


def _layer_of(item: pytest.Item) -> str | None:
    try:
        layer = item.path.relative_to(TESTS_DIR).parts[0]
    except ValueError:
        return None
    return layer if layer in TEST_LAYERS else None


def _has_failed(item: pytest.Item) -> bool:
    reports = item.stash.get(PHASE_REPORT_KEY, {})
    return any(report.failed for report in reports.values())


def _capture_failure_screenshot(driver: WebDriver, directory: Path, test_id: str) -> None:
    try:
        save_screenshot(driver, failure_screenshot_path(directory, test_id))
    except Exception:
        # A screenshot problem must never hide the original test failure.
        logger.exception("Failure screenshot could not be captured for %s", test_id)


def _quit(driver: WebDriver) -> None:
    try:
        driver.quit()
        logger.info("Browser closed")
    except WebDriverException:
        logger.exception("Browser did not quit cleanly")


def _friendly_name(function: object) -> str:
    """``test_known_character_has_all_attributes`` becomes "Known character has all attributes"."""
    words = getattr(function, "__name__", "").removeprefix("test_").replace("_", " ").strip()
    return words[:1].upper() + words[1:]
