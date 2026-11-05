"""Behaviour tests for a Practice take in Recordings while its analysis runs, through jsdom.

``tests/web_golden/recordings_practice_pending.mjs`` boots the app, saves a take in
Practice and opens Recordings: the take's row with its phase and bar, its panel with the
progress and the take's Practice numbers, and the reading that replaces the panel when the
analysis finishes. The job events come from a recording fake of ``watchJob``.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_web.practice_flow_harness import run_harness

pytestmark = pytest.mark.xdist_group(name="recordings_practice_pending")

MEASURING = [["Resonance", "Measuring…"], ["Expressiveness", "Measuring…"]]


@pytest.fixture(scope="module")
def pending() -> dict[str, Any]:
    """Run every harness case once and return {case: observations}."""
    return run_harness("recordings_practice_pending.mjs")


def test_a_take_saved_in_practice_is_a_row_in_recordings_at_once(pending) -> None:
    """Right after Save the row is there, queued; a progress event gives it the
    analyzer's words and moves its bar. Practice and Recordings read one stream."""
    case = pending["saved_take_in_recordings"]
    assert case["streams"] == 1
    assert case["queued"] == {
        "state": "queued", "name": "Free practice", "caption": "Queued", "bar": None, "opens": True,
    }
    assert case["transcribing"] == {
        "state": "analyzing",
        "name": "Free practice",
        "caption": "Transcribing with Whisper...",
        "bar": "35 %",
        "opens": True,
    }


def test_the_pending_row_opens_its_progress_and_practice_numbers(pending) -> None:
    """Pressing the row opens #recordings/<id>: the progress notice, the take's pitch
    (198.4 Hz) and time in band (43.6 %) from its practice record with the caption, and
    Measuring… for resonance and expressiveness. A progress event moves the panel's bar."""
    case = pending["saved_take_in_recordings"]
    assert case["hash"] == "#recordings/job-7"
    numbers = [["Pitch", "198 Hz"], ["Time in your band", "44 %"]]
    caption = "From Practice. The full analysis replaces these when it finishes."
    assert case["pending"] == {
        "title": "Analyzing Free practice",
        "caption": "Transcribing, step 2 of 4",
        "bar": 35,
        "cells": numbers + MEASURING,
        "note": caption,
    }
    assert case["analyzing"]["caption"] == "Analyzing, step 3 of 4"
    assert case["analyzing"]["bar"] == 70


def test_the_done_event_turns_the_panel_into_the_reading_and_the_row_into_the_recording(
    pending,
) -> None:
    after = pending["saved_take_in_recordings"]["afterDone"]
    assert after["panel"] is None
    assert after["sessions"] == ["job-7"]
    assert after["readingShown"] is True
    assert after["rowAsJob"] is None
    assert after["recordingRow"] == "Free practice"


def test_a_failed_analysis_says_so_in_the_panel(pending) -> None:
    """Without a practice record the panel shows the progress and Measuring… alone;
    a failure replaces the progress with the row's failure text."""
    case = pending["failed_take_panel"]
    assert case["before"] == {
        "title": "Analyzing Free practice",
        "caption": "Waiting for the analyzer, step 1 of 4",
        "bar": 0,
        "cells": MEASURING,
        "note": None,
    }
    assert case["failed"] == [
        "Couldn't finish Free practice",
        "The analysis failed. The recording is saved, so you can retry the analysis.",
    ]
