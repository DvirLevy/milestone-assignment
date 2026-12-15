"""The plain-language step recorder used by the readable HTML report."""

import pytest

from briefcam_automation.utils.steps import (
    Outcome,
    render_html,
    start_recording,
    step,
    stop_recording,
    verify,
)


@pytest.fixture(autouse=True)
def _clean_recorder() -> None:
    yield
    stop_recording()


def test_steps_and_checks_are_recorded_in_order() -> None:
    recorder = start_recording()

    with step("Open the page"):
        verify("The title is shown", True, actual="Home")
    with step("Click save"):
        pass

    assert [s.title for s in recorder.steps] == ["Open the page", "Click save"]
    assert recorder.steps[0].checks[0].actual == "Home"
    assert all(s.outcome is Outcome.PASSED for s in recorder.steps)


def test_failed_check_fails_the_step_and_states_what_was_seen() -> None:
    recorder = start_recording()

    with pytest.raises(AssertionError, match=r"The answer is 42 \(actually: 41\)"), step("Ask"):
        verify("The answer is 42", False, actual=41)

    assert recorder.steps[0].outcome is Outcome.FAILED
    assert recorder.steps[0].checks[0].outcome is Outcome.FAILED
    assert "42" in recorder.steps[0].error


def test_steps_work_without_a_recorder() -> None:
    stop_recording()

    with step("Nobody is listening"):
        verify("Still checked", True)

    with pytest.raises(AssertionError), step("Still fails"):
        verify("Still checked", False)


def test_rendered_html_escapes_text_and_marks_outcomes() -> None:
    recorder = start_recording()
    with step("Type <b>bold</b>"):
        verify("Shows & works", True, actual="<x>")

    html = render_html("Summary <i>", recorder.steps)

    assert "&lt;b&gt;bold&lt;/b&gt;" in html
    assert "Shows &amp; works" in html
    assert "&lt;x&gt;" in html
    assert "Summary &lt;i&gt;" in html
    assert "<b>bold</b>" not in html
