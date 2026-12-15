"""Offline tests of the image page object using ``data:`` pages (no network)."""

from pathlib import Path

import pytest
from selenium.webdriver.remote.webdriver import WebDriver

from briefcam_automation.ui.pages.character_image_page import CharacterImagePage

SHORT_TIMEOUT = 1.5
PNG_1X1 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/"
    "iZk9HQAAAABJRU5ErkJggg=="
)
VALID_PAGE = (
    f"data:text/html,<img style='width:80px;height:80px' src='data:image/png;base64,{PNG_1X1}'>"
)
BROKEN_PAGE = "data:text/html,<img style='width:80px;height:80px' src='data:image/png;base64,AAAA'>"
NO_IMAGE_PAGE = "data:text/html,<h1>no image here</h1>"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@pytest.fixture
def page(driver: WebDriver) -> CharacterImagePage:
    return CharacterImagePage(driver, wait_timeout=SHORT_TIMEOUT)


def test_valid_image_is_reported_as_loaded(page: CharacterImagePage) -> None:
    page.open(VALID_PAGE)

    state = page.wait_until_loaded()

    assert state is not None, "valid image should load"
    assert state.displayed
    assert state.complete
    assert state.natural_width == 1


def test_broken_image_is_displayed_but_not_loaded(page: CharacterImagePage) -> None:
    page.open(BROKEN_PAGE)

    assert page.wait_until_loaded() is None

    state = page.state()
    assert state is not None
    assert state.displayed, "a broken image still occupies space, so visibility alone is not enough"
    assert state.complete
    assert state.natural_width == 0
    assert not state.loaded


def test_page_without_image_has_no_state_and_never_loads(page: CharacterImagePage) -> None:
    page.open(NO_IMAGE_PAGE)

    assert page.state() is None
    assert page.wait_until_loaded() is None


def test_element_screenshot_is_a_png_file(page: CharacterImagePage, tmp_path: Path) -> None:
    page.open(VALID_PAGE)
    assert page.wait_until_loaded() is not None

    saved = page.save_screenshot(tmp_path / "shots" / "image.png")

    assert saved.read_bytes().startswith(PNG_SIGNATURE)
