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

logger = logging.getLogger(__name__)

TESTS_DIR = Path(__file__).parent
TEST_LAYERS = ("unit", "api", "ui")
PHASE_REPORT_KEY = pytest.StashKey[dict[str, pytest.TestReport]]()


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
    return report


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
