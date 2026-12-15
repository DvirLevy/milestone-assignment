"""Offline tests of the image page object using ``data:`` pages (no network)."""

from pathlib import Path

import pytest
from selenium.webdriver.remote.webdriver import WebDriver

from briefcam_automation.ui.pages.character_image_page import CharacterImagePage
from briefcam_automation.utils.steps import step, verify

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


@pytest.mark.functional
def test_valid_image_is_reported_as_loaded(page: CharacterImagePage) -> None:
    """A page with a good picture is reported as loaded."""
    with step("Open a page that contains a valid picture"):
        page.open(VALID_PAGE)

    with step("Wait for the picture to load"):
        state = page.wait_until_loaded()
        verify("The picture is reported as loaded", state is not None)
        assert state is not None

    with step("Check what the user sees"):
        verify("The picture is visible", state.displayed)
        verify("The browser finished loading it", state.complete)
        verify(
            "The picture has real content (width 1 pixel)",
            state.natural_width == 1,
            actual=state.natural_width,
        )


@pytest.mark.negative
def test_broken_image_is_displayed_but_not_loaded(page: CharacterImagePage) -> None:
    """A broken picture takes up space on the page but is NOT reported as loaded."""
    with step("Open a page whose picture file is corrupted"):
        page.open(BROKEN_PAGE)

    with step("Wait for the picture to load"):
        verify("The picture never finishes loading successfully", page.wait_until_loaded() is None)

    with step("Check how the broken picture looks to the user"):
        state = page.state()
        assert state is not None
        verify(
            "It still occupies space, so visibility alone cannot prove it loaded",
            state.displayed,
        )
        verify("The browser stopped trying", state.complete)
        verify(
            "It has no real content (width 0)", state.natural_width == 0, actual=state.natural_width
        )
        verify("It is not counted as loaded", not state.loaded)


@pytest.mark.negative
def test_page_without_image_has_no_state_and_never_loads(page: CharacterImagePage) -> None:
    """A page with no picture at all is handled calmly: nothing to report, nothing loads."""
    with step("Open a page that has text but no picture"):
        page.open(NO_IMAGE_PAGE)

    with step("Look for a picture"):
        verify("No picture is found on the page", page.state() is None)
        verify("Waiting for a picture ends with 'not loaded'", page.wait_until_loaded() is None)


@pytest.mark.functional
def test_element_screenshot_is_a_png_file(page: CharacterImagePage, tmp_path: Path) -> None:
    """A screenshot of just the picture is saved as a real PNG file."""
    with step("Open a page that contains a valid picture"):
        page.open(VALID_PAGE)
        verify("The picture loaded", page.wait_until_loaded() is not None)

    with step("Take a screenshot of the picture and save it"):
        saved = page.save_screenshot(tmp_path / "shots" / "image.png")

    with step("Check the saved file"):
        verify("The file is a valid PNG image", saved.read_bytes().startswith(PNG_SIGNATURE))
