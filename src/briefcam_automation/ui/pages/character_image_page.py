"""Page Object for a character image opened directly in the browser.

Chrome renders an image URL as a single-image document, so the page contains one ``<img>``.
The page object exposes state and waits; assertions belong to the tests.
"""

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from selenium.common.exceptions import StaleElementReferenceException, TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support.ui import WebDriverWait

from briefcam_automation.utils.screenshots import save_element_screenshot

logger = logging.getLogger(__name__)

_IMAGE_STATE_SCRIPT = """
const image = arguments[0];
return {
  complete: image.complete,
  naturalWidth: image.naturalWidth,
  naturalHeight: image.naturalHeight,
  src: image.currentSrc || image.src,
};
"""


@dataclass(frozen=True)
class ImageState:
    """Observable state of the image element."""

    displayed: bool
    complete: bool
    natural_width: int
    natural_height: int
    src: str

    @property
    def loaded(self) -> bool:
        """True when the image is visible and actually decoded (not a broken image)."""
        return self.displayed and self.complete and self.natural_width > 0

    def describe(self) -> str:
        """One-line description for assertion messages."""
        return (
            f"displayed={self.displayed} complete={self.complete} "
            f"naturalWidth={self.natural_width} naturalHeight={self.natural_height} src={self.src}"
        )


class CharacterImagePage:
    """Opens an image URL and reports whether the image really loaded."""

    IMAGE = (By.TAG_NAME, "img")

    def __init__(self, driver: WebDriver, wait_timeout: float) -> None:
        self._driver = driver
        self._wait = WebDriverWait(
            driver, wait_timeout, ignored_exceptions=(StaleElementReferenceException,)
        )

    def open(self, image_url: str) -> None:
        """Navigate to the image URL."""
        logger.info("Opening image %s", image_url)
        self._driver.get(image_url)

    def wait_until_loaded(self) -> ImageState | None:
        """Wait until the image is displayed and decoded.

        Returns the loaded state, or ``None`` if the wait timed out; use ``state()`` to
        diagnose. Waiting is explicit and polls real conditions, never a fixed sleep.
        """
        try:
            return self._wait.until(self._loaded_state_or_false)
        except TimeoutException:
            logger.warning("Image did not load within the wait timeout")
            return None

    def state(self) -> ImageState | None:
        """Current image state, or ``None`` when the page has no image element."""
        elements = self._driver.find_elements(*self.IMAGE)
        if not elements:
            return None
        return self._read_state(elements[0])

    def save_screenshot(self, path: Path) -> Path:
        """Save an element-level screenshot of the image."""
        return save_element_screenshot(self._driver.find_element(*self.IMAGE), path)

    def _loaded_state_or_false(self, _: WebDriver) -> ImageState | bool:
        state = self.state()
        return state if state is not None and state.loaded else False

    def _read_state(self, image: WebElement) -> ImageState:
        raw: dict[str, Any] = self._driver.execute_script(_IMAGE_STATE_SCRIPT, image)
        return ImageState(
            displayed=image.is_displayed(),
            complete=bool(raw["complete"]),
            natural_width=int(raw["naturalWidth"]),
            natural_height=int(raw["naturalHeight"]),
            src=str(raw["src"]),
        )
