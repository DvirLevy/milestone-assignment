"""Command-line entry point for the Task 1 flow.

Exit codes: 0 success, 1 runtime failure (API, validation, selection, filesystem),
2 invalid configuration or arguments.
"""

import argparse
import logging
import random
import sys
from collections.abc import Sequence

from briefcam_automation.api.http_client import HttpClient
from briefcam_automation.api.rick_and_morty_client import RickAndMortyClient
from briefcam_automation.config import load_settings
from briefcam_automation.exceptions import AutomationError, ConfigurationError
from briefcam_automation.logging_config import (
    configure_logging,
    install_process_logging_policy,
    new_execution_id,
)
from briefcam_automation.services.character_service import CharacterService
from briefcam_automation.services.introductions import render_report, write_report

logger = logging.getLogger(__name__)

EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_CONFIG = 2


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser; options override environment configuration."""
    parser = argparse.ArgumentParser(
        prog="python -m briefcam_automation.main",
        description="Pick two random characters from a large episode and introduce them.",
    )
    parser.add_argument("--env", help="Environment to load (dev, test). Default: AUTOMATION_ENV.")
    parser.add_argument("--seed", type=int, help="Seed for reproducible random selection.")
    parser.add_argument(
        "--min-characters", type=int, help="Minimum characters an episode must have."
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the flow and return the process exit code."""
    args = build_parser().parse_args(argv)
    overrides = {
        key: value
        for key, value in {
            "random_seed": args.seed,
            "min_episode_characters": args.min_characters,
        }.items()
        if value is not None
    }
    try:
        settings = load_settings(args.env, **overrides)
    except ConfigurationError as exc:
        sys.stderr.write(f"Configuration error: {exc}\n")
        return EXIT_CONFIG

    install_process_logging_policy()
    log_path = configure_logging(
        settings.log_level, settings.logs_dir, execution_id=new_execution_id()
    )
    logger.info("Started (env=%s, seed=%s, log=%s)", settings.env, settings.random_seed, log_path)

    try:
        with HttpClient.from_settings(settings) as http:
            service = CharacterService(
                RickAndMortyClient(http),
                random.Random(settings.random_seed),
                settings.min_episode_characters,
            )
            pair = service.pick_character_pair()
        report = render_report(pair.first, pair.second, pair.comparison)
        path = write_report(settings.artifacts_dir, report)
    except AutomationError:
        logger.exception("Run failed")
        return EXIT_FAILURE

    sys.stdout.write(f"{report}\nSaved to {path}\n")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
