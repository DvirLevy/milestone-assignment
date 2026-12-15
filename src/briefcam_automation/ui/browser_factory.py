"""Creates configured WebDriver instances. One instance per caller, never a singleton."""

import logging

from selenium import webdriver
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.remote.webdriver import WebDriver

from briefcam_automation.config import Settings
from briefcam_automation.exceptions import BrowserError

logger = logging.getLogger(__name__)


class BrowserFactory:
    """Builds WebDriver instances from settings.

    Locally Selenium Manager resolves the driver. When ``chromedriver_path`` is configured
    (Docker) that binary is used directly and nothing is downloaded at runtime.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def create(self) -> WebDriver:
        """Start and configure a new browser. The caller owns it and must call ``quit()``."""
        try:
            driver = webdriver.Chrome(options=self._chrome_options(), service=self._service())
        except WebDriverException as exc:
            raise BrowserError(f"Could not start Chrome: {exc.msg}") from exc

        try:
            driver.set_page_load_timeout(self._settings.page_load_timeout)
        except WebDriverException as exc:
            driver.quit()
            raise BrowserError("Could not configure the browser") from exc

        logger.info(
            "Started Chrome %s (headless=%s)",
            driver.capabilities.get("browserVersion", "unknown"),
            self._settings.headless,
        )
        return driver

    def _service(self) -> ChromeService | None:
        path = self._settings.chromedriver_path
        return ChromeService(executable_path=str(path)) if path else None

    def _chrome_options(self) -> ChromeOptions:
        settings = self._settings
        options = ChromeOptions()
        if settings.chrome_binary:
            options.binary_location = str(settings.chrome_binary)
        if settings.headless:
            options.add_argument("--headless=new")
        if settings.chrome_no_sandbox:
            options.add_argument("--no-sandbox")
            options.add_argument("--disable-dev-shm-usage")
        options.add_argument(f"--window-size={settings.window_width},{settings.window_height}")
        return options
