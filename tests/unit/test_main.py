"""Unit tests for the command-line flow with mocked HTTP (AUT-FR-11)."""

from pathlib import Path

import pytest
import responses

from briefcam_automation.main import EXIT_CONFIG, EXIT_FAILURE, EXIT_OK, main
from briefcam_automation.services.introductions import INTRODUCTIONS_FILENAME

from .conftest import BASE_URL, CharacterPayloadFactory, EpisodePayloadFactory

pytestmark = pytest.mark.usefixtures("isolated_env")


@pytest.fixture
def isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, base_url: str) -> None:
    """Point the flow at the mocked API and a temp artifacts directory."""
    monkeypatch.setenv("AUTOMATION_API_BASE_URL", base_url)
    monkeypatch.setenv("AUTOMATION_ARTIFACTS_DIR", str(tmp_path / "artifacts"))
    monkeypatch.setenv("AUTOMATION_HTTP_MAX_RETRIES", "0")


@responses.activate
def test_run_writes_introductions_and_returns_success(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    episode_payload: EpisodePayloadFactory,
    character_payload: CharacterPayloadFactory,
) -> None:
    responses.get(
        f"{BASE_URL}/episode",
        json={
            "info": {"count": 1, "pages": 1, "next": None},
            "results": [episode_payload(1, character_count=2)],
        },
    )
    responses.get(
        url=f"{BASE_URL}/character/1,2",
        json=[character_payload(1), character_payload(2)],
    )
    responses.get(
        url=f"{BASE_URL}/character/2,1",
        json=[character_payload(1), character_payload(2)],
    )

    exit_code = main(["--env", "test", "--seed", "1", "--min-characters", "2"])

    report = (tmp_path / "artifacts" / INTRODUCTIONS_FILENAME).read_text(encoding="utf-8")
    assert exit_code == EXIT_OK
    assert "Hi, I'm Character 1" in report
    assert "Hi, I'm Character 2" in report
    assert "SAME location" in report
    assert "Saved to" in capsys.readouterr().out


@responses.activate
def test_api_outage_returns_failure_and_writes_no_file(tmp_path: Path) -> None:
    responses.get(f"{BASE_URL}/episode", status=503)

    exit_code = main(["--env", "test"])

    assert exit_code == EXIT_FAILURE
    assert not (tmp_path / "artifacts" / INTRODUCTIONS_FILENAME).exists()


@responses.activate
def test_no_eligible_episode_returns_failure(episode_payload: EpisodePayloadFactory) -> None:
    responses.get(
        f"{BASE_URL}/episode",
        json={
            "info": {"count": 1, "pages": 1, "next": None},
            "results": [episode_payload(1, character_count=3)],
        },
    )

    assert main(["--env", "test", "--min-characters", "30"]) == EXIT_FAILURE


def test_unknown_environment_returns_config_error(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = main(["--env", "does-not-exist"])

    assert exit_code == EXIT_CONFIG
    assert "Configuration error" in capsys.readouterr().err
