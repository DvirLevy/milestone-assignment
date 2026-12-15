"""Unit tests for centralized logging."""

import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

from briefcam_automation.logging_config import configure_logging


@pytest.fixture(autouse=True)
def _restore_root_logger() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    for handler in list(root.handlers):
        if handler not in handlers:
            root.removeHandler(handler)
            handler.close()
    root.setLevel(level)


def test_log_lines_carry_utc_timestamp_and_execution_id(tmp_path: Path) -> None:
    log_file = configure_logging("INFO", tmp_path, execution_id="run-42", console=False)

    logging.getLogger("briefcam.test").info("hello")
    for handler in logging.getLogger().handlers:
        handler.flush()

    line = next(row for row in log_file.read_text().splitlines() if row.endswith("hello"))
    assert "Z | INFO" in line
    assert "| run-42 |" in line
    assert "| briefcam.test |" in line


def test_secrets_are_redacted_in_log_file(tmp_path: Path) -> None:
    log_file = configure_logging("INFO", tmp_path, execution_id="run-1", console=False)

    logging.getLogger("briefcam.test").info("Authorization: Bearer abc.def.ghi")
    for handler in logging.getLogger().handlers:
        handler.flush()

    assert "abc.def.ghi" not in log_file.read_text()


def test_reconfiguring_does_not_duplicate_handlers(tmp_path: Path) -> None:
    configure_logging("INFO", tmp_path, execution_id="a", console=False)
    first = len(logging.getLogger().handlers)

    configure_logging("INFO", tmp_path, execution_id="b", console=False)

    assert len(logging.getLogger().handlers) == first
