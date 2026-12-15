"""Shared fixtures and hooks: settings, logging, HTTP client, browser lifecycle."""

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
    render_html,
    start_recording,
    stop_recording,
)

logger = logging.getLogger(__name__)

TESTS_DIR = Path(__file__).parent
TEST_LAYERS = ("unit", "api", "ui")
PHASE_REPORT_KEY = pytest.StashKey[dict[str, pytest.TestReport]]()
STEPS_KEY = pytest.StashKey[StepRecorder]()
STEPS_STYLE = (
    "<style>"
    ".scenario ol,.scenario ul{margin:.3em 0;padding-left:1.4em}"
    ".scenario li{margin:.15em 0;list-style:none;color:#222}"
    ".step.passed>span,.check.passed{color:#2e7d32}"
    ".step.failed>span,.check.failed,.step-error{color:#c62828}"
    ".checks{font-size:.95em}.scenario em{color:#555}"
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
    if report.when == "call":
        recorder = item.stash.get(STEPS_KEY, None)
        summary = _first_line(getattr(item, "function", None))
        steps = recorder.steps if recorder else []
        report.scenario_html = render_html(summary, steps) if (summary or steps) else ""
    return report


def pytest_html_results_table_header(cells: list[str]) -> None:
    """Add a plain-language column after the technical test id."""
    cells.insert(2, "<th>What the test does, step by step</th>")


def pytest_html_results_table_row(report: pytest.TestReport, cells: list[str]) -> None:
    """Fill the column with the scenario recorded by the ``step`` helper."""
    html_block = getattr(report, "scenario_html", "")
    cells.insert(2, f"<td>{STEPS_STYLE + html_block if html_block else ''}</td>")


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
