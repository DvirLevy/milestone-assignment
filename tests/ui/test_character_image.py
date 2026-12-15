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


def test_selected_character_image_is_displayed_loaded_and_captured(
    driver: WebDriver, settings: Settings, selected_character: Character
) -> None:
    page = CharacterImagePage(driver, settings.explicit_wait_timeout)
    image_url = str(selected_character.image)

    page.open(image_url)
    state = page.wait_until_loaded()

    assert state is not None, f"image did not load within timeout; state: {page.state()}"
    assert state.displayed, state.describe()
    assert state.complete, state.describe()
    assert state.natural_width > 0, state.describe()
    assert state.natural_height > 0, state.describe()
    assert driver.current_url == image_url
    assert AVATAR_URL_PATTERN.search(state.src), state.describe()

    path = character_screenshot_path(
        settings.screenshots_dir, selected_character.name, selected_character.id, datetime.now(UTC)
    )
    saved = page.save_screenshot(path)

    assert SCREENSHOT_NAME_PATTERN.match(saved.name), saved.name
    assert saved.read_bytes().startswith(PNG_SIGNATURE)
