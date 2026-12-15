"""Centralized logging: UTC timestamps, execution id, secret redaction, no duplicate handlers."""

import logging
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from briefcam_automation.utils.sanitize import redact_text

LOG_FORMAT = (
    "%(asctime)s.%(msecs)03dZ | %(levelname)-8s | %(execution_id)s | %(name)s | %(message)s"
)
DATE_FORMAT = "%Y-%m-%dT%H:%M:%S"
CONSOLE_HANDLER_NAME = "briefcam.console"
FILE_HANDLER_NAME = "briefcam.file"
NOISY_LOGGERS = ("urllib3", "selenium")
DEFAULT_EXECUTION_ID = "-"

_execution_id = DEFAULT_EXECUTION_ID


def new_execution_id() -> str:
    """Return a short unique identifier for one process execution."""
    return uuid.uuid4().hex[:12]


class _ContextRecordFactory:
    """Wraps the record factory: adds the execution id and redacts secrets at creation time."""

    def __init__(self, wrapped: Callable[..., logging.LogRecord]) -> None:
        self.wrapped = wrapped

    def __call__(self, *args: Any, **kwargs: Any) -> logging.LogRecord:
        record = self.wrapped(*args, **kwargs)
        record.execution_id = _execution_id
        try:
            message = record.getMessage()
        except (TypeError, ValueError):
            return record
        record.msg = redact_text(message)
        record.args = ()
        return record


def install_process_logging_policy(execution_id: str | None = None) -> str:
    """Set the execution id, redact secrets and use UTC in every log record (idempotent).

    Returns:
        The execution id now in effect.
    """
    global _execution_id
    if execution_id is not None:
        _execution_id = execution_id
    current_factory = logging.getLogRecordFactory()
    if not isinstance(current_factory, _ContextRecordFactory):
        logging.setLogRecordFactory(_ContextRecordFactory(current_factory))
    logging.Formatter.converter = time.gmtime
    return _execution_id


class RedactingUtcFormatter(logging.Formatter):
    """Formats records in UTC and redacts secrets from the message and traceback."""

    converter = time.gmtime

    def format(self, record: logging.LogRecord) -> str:
        """Format the record, then redact sensitive values."""
        return redact_text(super().format(record))


def configure_logging(
    level: str,
    log_dir: Path,
    *,
    execution_id: str | None = None,
    console: bool = True,
) -> Path:
    """Configure root logging, replacing handlers created by a previous call.

    Args:
        level: Root log level name.
        log_dir: Directory for the execution log file.
        execution_id: Identifier added to every record; generated when omitted.
        console: Also log to stderr. Disable under pytest, which captures logs itself.

    Returns:
        Path of the execution log file.
    """
    active_id = install_process_logging_policy(execution_id or new_execution_id())
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"execution_{datetime.now(UTC):%Y%m%dT%H%M%SZ}.log"

    root = logging.getLogger()
    for handler in list(root.handlers):
        if handler.get_name() in (CONSOLE_HANDLER_NAME, FILE_HANDLER_NAME):
            root.removeHandler(handler)
            handler.close()

    formatter = RedactingUtcFormatter(LOG_FORMAT, DATE_FORMAT)
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.set_name(FILE_HANDLER_NAME)
    handlers: list[logging.Handler] = [file_handler]
    if console:
        console_handler = logging.StreamHandler()
        console_handler.set_name(CONSOLE_HANDLER_NAME)
        handlers.append(console_handler)

    for handler in handlers:
        handler.setFormatter(formatter)
        root.addHandler(handler)
    root.setLevel(level)

    for name in NOISY_LOGGERS:
        logging.getLogger(name).setLevel(max(logging.WARNING, root.level))

    logging.getLogger(__name__).info(
        "Logging configured: level=%s execution_id=%s file=%s", level, active_id, log_file
    )
    return log_file
