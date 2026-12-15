"""Unit tests for Chrome option construction (no browser is started)."""

from pathlib import Path

from briefcam_automation.config import Settings
from briefcam_automation.ui.browser_factory import BrowserFactory


def make_settings(**overrides: object) -> Settings:
    return Settings(env="test", **overrides)


def test_headless_and_window_size_come_from_settings() -> None:
    options = BrowserFactory(
        make_settings(headless=True, window_width=800, window_height=600)
    )._chrome_options()

    assert "--headless=new" in options.arguments
    assert "--window-size=800,600" in options.arguments


def test_headed_mode_omits_headless_flag() -> None:
    options = BrowserFactory(make_settings(headless=False))._chrome_options()

    assert "--headless=new" not in options.arguments


def test_container_flags_are_opt_in() -> None:
    default = BrowserFactory(make_settings())._chrome_options()
    container = BrowserFactory(make_settings(chrome_no_sandbox=True))._chrome_options()

    assert "--no-sandbox" not in default.arguments
    assert {"--no-sandbox", "--disable-dev-shm-usage"} <= set(container.arguments)


def test_explicit_binary_and_driver_paths_are_used() -> None:
    settings = make_settings(
        chrome_binary=Path("/opt/chrome/chrome"), chromedriver_path=Path("/opt/chromedriver")
    )
    factory = BrowserFactory(settings)

    assert factory._chrome_options().binary_location == "/opt/chrome/chrome"
    assert factory._service() is not None
    assert factory._service().path == "/opt/chromedriver"


def test_selenium_manager_is_used_when_no_driver_path() -> None:
    assert BrowserFactory(make_settings())._service() is None
