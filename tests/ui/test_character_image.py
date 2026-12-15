"""UI test: open a seeded random character's image in Chrome and verify it really loaded."""

import random
import re
from datetime import UTC, datetime

import pytest
from selenium.webdriver.remote.webdriver import WebDriver

from briefcam_automation.api.http_client import HttpClient
from briefcam_automation.api.rick_and_morty_client import RickAndMortyClient
from briefcam_automation.config import Settings
from briefcam_automation.models.character import Character
from briefcam_automation.services.character_service import CharacterService
from briefcam_automation.ui.pages.character_image_page import CharacterImagePage
from briefcam_automation.utils.screenshots import character_screenshot_path
from briefcam_automation.utils.steps import step, verify

AVATAR_URL_PATTERN = re.compile(r"/avatar/\d+\.(jpe?g|png)$")
SCREENSHOT_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_]+-\d+-\d{8}T\d{6}Z\.png$")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@pytest.fixture
def selected_character(
    settings: Settings, http_client: HttpClient, rng: random.Random
) -> Character:
    """One of the two characters chosen by the Task 1 selection (seeded)."""
    service = CharacterService(
        RickAndMortyClient(http_client), rng, settings.min_episode_characters
    )
    return service.pick_character_pair().first


@pytest.mark.functional
def test_selected_character_image_is_displayed_loaded_and_captured(
    driver: WebDriver, settings: Settings, selected_character: Character
) -> None:
    """A random character's picture opens in the browser, really loads, and is photographed."""
    page = CharacterImagePage(driver, settings.explicit_wait_timeout)
    image_url = str(selected_character.image)

    with step(f"Open the picture of {selected_character.name} in the browser"):
        page.open(image_url)

    with step("Wait for the picture to finish loading"):
        state = page.wait_until_loaded()
        verify(
            "The picture loaded within the time limit",
            state is not None,
            actual=page.state() if state is None else "loaded",
        )
        assert state is not None

    with step("Check that the user really sees the picture"):
        verify("The picture is visible on the page", state.displayed, actual=state.describe())
        verify("The browser finished loading it", state.complete, actual=state.describe())
        verify(
            "It is a real image, not an empty or broken one",
            state.natural_width > 0 and state.natural_height > 0,
            actual=f"{state.natural_width}x{state.natural_height} pixels",
        )
        verify(
            "The browser is on the picture's address",
            driver.current_url == image_url,
            actual=driver.current_url,
        )
        verify(
            "The picture comes from the character avatar folder",
            bool(AVATAR_URL_PATTERN.search(state.src)),
            actual=state.src,
        )

    with step("Take a screenshot of the picture and save it"):
        path = character_screenshot_path(
            settings.screenshots_dir,
            selected_character.name,
            selected_character.id,
            datetime.now(UTC),
        )
        saved = page.save_screenshot(path)
        verify(
            "The file name has the character name and a timestamp",
            bool(SCREENSHOT_NAME_PATTERN.match(saved.name)),
            actual=saved.name,
        )
        verify("The saved file is a valid PNG image", saved.read_bytes().startswith(PNG_SIGNATURE))
