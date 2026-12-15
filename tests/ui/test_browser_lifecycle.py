"""Framework smoke test: the browser starts headless, renders local content and shuts down.

Uses a ``data:`` URL, so it needs Chrome but no network access.
"""

from pathlib import Path

import pytest
from selenium.webdriver.remote.webdriver import WebDriver

from briefcam_automation.utils.screenshots import save_screenshot
from briefcam_automation.utils.steps import step, verify

PAGE = "data:text/html,<title>framework-smoke</title><h1 id='h'>ok</h1>"


@pytest.mark.sanity
def test_browser_renders_local_page_and_saves_screenshot(driver: WebDriver, tmp_path: Path) -> None:
    """Smoke test: the browser starts, shows a simple page and can take a screenshot."""
    with step("Start the browser and open a simple local page"):
        driver.get(PAGE)

    with step("Check the page opened"):
        verify(
            "The page title is 'framework-smoke'",
            driver.title == "framework-smoke",
            actual=driver.title,
        )

    with step("Take a screenshot of the whole page"):
        shot = save_screenshot(driver, tmp_path / "smoke.png")
        verify(
            "The screenshot file is not empty",
            shot.stat().st_size > 0,
            actual=f"{shot.stat().st_size} bytes",
        )
