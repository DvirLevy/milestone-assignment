"""Framework smoke test: the browser starts headless, renders local content and shuts down.

Uses a ``data:`` URL, so it needs Chrome but no network access.
"""

from pathlib import Path

from selenium.webdriver.remote.webdriver import WebDriver

from briefcam_automation.utils.screenshots import save_screenshot

PAGE = "data:text/html,<title>framework-smoke</title><h1 id='h'>ok</h1>"


def test_browser_renders_local_page_and_saves_screenshot(driver: WebDriver, tmp_path: Path) -> None:
    driver.get(PAGE)

    assert driver.title == "framework-smoke"
    shot = save_screenshot(driver, tmp_path / "smoke.png")
    assert shot.stat().st_size > 0
