"""Plain-language test steps for human-readable reports.

A test describes what a *user* does and what they should see, one sentence at a time::

    with step("Ask the service for character number 1"):
        character = client.get_character(1)
        verify("The character's name is Rick Sanchez", character.name == "Rick Sanchez",
               actual=character.name)

Each step and check is logged and recorded. The pytest plugin in ``tests/conftest.py`` renders
the recording in the HTML report, so people who do not read code can follow the scenario.
"""

import html
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from enum import StrEnum

logger = logging.getLogger(__name__)


class Outcome(StrEnum):
    """Result of a step or a check."""

    PASSED = "passed"
    FAILED = "failed"


@dataclass
class Check:
    """One verification made inside a step: what was expected and what was seen."""

    description: str
    outcome: Outcome
    actual: str = ""


@dataclass
class Step:
    """One user-level action, with the checks made while performing it."""

    title: str
    outcome: Outcome = Outcome.PASSED
    checks: list[Check] = field(default_factory=list)
    error: str = ""


class StepRecorder:
    """Collects the steps of one test, in order."""

    def __init__(self) -> None:
        self.steps: list[Step] = []


_current_recorder: ContextVar[StepRecorder | None] = ContextVar("step_recorder", default=None)
_current_step: ContextVar[Step | None] = ContextVar("current_step", default=None)


def start_recording() -> StepRecorder:
    """Begin recording for the current test and return its recorder."""
    recorder = StepRecorder()
    _current_recorder.set(recorder)
    _current_step.set(None)
    return recorder


def stop_recording() -> None:
    """Stop recording; later ``step`` calls are only logged."""
    _current_recorder.set(None)
    _current_step.set(None)


@contextmanager
def step(title: str) -> Iterator[Step]:
    """Describe one user action. Fails the step (and re-raises) if anything inside fails."""
    recorded = Step(title=title)
    recorder = _current_recorder.get()
    if recorder is not None:
        recorder.steps.append(recorded)
    token = _current_step.set(recorded)
    logger.info("STEP: %s", title)
    try:
        yield recorded
    except BaseException as exc:
        recorded.outcome = Outcome.FAILED
        recorded.error = str(exc) or type(exc).__name__
        logger.error("STEP FAILED: %s: %s", title, recorded.error)
        raise
    finally:
        _current_step.reset(token)


def verify(description: str, condition: object, *, actual: object = None) -> None:
    """Check one expectation, in plain words, and record it under the current step.

    Raises:
        AssertionError: The condition is false. The message states the expectation and, when
            given, what was actually seen.
    """
    passed = bool(condition)
    seen = "" if actual is None else str(actual)
    check = Check(description, Outcome.PASSED if passed else Outcome.FAILED, seen)
    active = _current_step.get()
    if active is not None:
        active.checks.append(check)
    logger.info(
        "CHECK %s: %s%s",
        check.outcome.value.upper(),
        description,
        f" (saw: {seen})" if seen else "",
    )
    if not passed:
        detail = f" (actually: {seen})" if seen else ""
        raise AssertionError(f"{description}{detail}")


_ICONS = {Outcome.PASSED: "&#10004;", Outcome.FAILED: "&#10008;"}


def render_html(summary: str, steps: list[Step]) -> str:
    """Render a test's summary and steps as a small, self-contained HTML block."""
    parts = ['<div class="scenario">']
    if summary:
        parts.append(f"<p><strong>{html.escape(summary)}</strong></p>")
    if steps:
        parts.append('<ol class="steps">')
        for item in steps:
            parts.append(
                f'<li class="step {item.outcome.value}">'
                f"<span>{_ICONS[item.outcome]}</span> {html.escape(item.title)}"
            )
            if item.checks:
                parts.append('<ul class="checks">')
                for check in item.checks:
                    seen = f" <em>(seen: {html.escape(check.actual)})</em>" if check.actual else ""
                    parts.append(
                        f'<li class="check {check.outcome.value}">{_ICONS[check.outcome]} '
                        f"{html.escape(check.description)}{seen}</li>"
                    )
                parts.append("</ul>")
            if item.error:
                parts.append(f'<div class="step-error">Problem: {html.escape(item.error)}</div>')
            parts.append("</li>")
        parts.append("</ol>")
    parts.append("</div>")
    return "".join(parts)
