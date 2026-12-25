"""Behavior tests for a Practice take in Recordings while its analysis runs, through jsdom.

``tests/web_golden/recordings_practice_pending.mjs`` boots the app, saves a take in
Practice and opens Recordings: the take's row with its phase and bar, its panel with the
progress and the take's Practice numbers, the reading that replaces the panel when the
analysis finishes, the failed panel with Try again, and a lost event stream that asks the
job's status before the row says anything. The job events come from a recording fake of
``watchJob``.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_web.practice_flow_harness import run_harness

pytestmark = pytest.mark.xdist_group(name="recordings_practice_pending")

# The app's placeholder for a value not there yet, three en dashes (live-gauge.ts).
DASHES = "\u2013 \u2013 \u2013"
PLACEHOLDERS = [["Resonance", DASHES], ["Expressiveness", DASHES]]
STILL_RUNNING = "From Practice. The full analysis replaces these when it finishes."
# A take without a band: its record has no time in band, so the panel shows its length.
NO_BAND = [["Pitch", "198 Hz"], ["Length", "0:20"]]
WAITING = {
    "title": "Analyzing Free practice",
    "caption": "Waiting for the analyzer, step 1 of 4",
    "bar": 0,
    "cells": NO_BAND + PLACEHOLDERS,
    "note": STILL_RUNNING,
}
QUEUED_ROW = {
    "state": "queued",
    "name": "Free practice",
    "caption": "Queued",
    "bar": None,
    "opens": True,
}
PRACTICE_ACTIONS = ["Open in Recordings", "Dismiss"]


@pytest.fixture(scope="module")
def pending() -> dict[str, Any]:
    """Run every harness case once and return {case: observations}."""
    return run_harness("recordings_practice_pending.mjs")


def test_a_take_saved_in_practice_is_a_row_in_recordings_at_once(pending) -> None:
    """Right after Save the row is there, queued; a progress event gives it the
    analyzer's words and moves its bar. Practice and Recordings read one stream."""
    case = pending["saved_take_in_recordings"]
    assert case["streams"] == 1
    assert case["queued"] == QUEUED_ROW
    assert case["transcribing"] == {
        "state": "analyzing",
        "name": "Free practice",
        "caption": "Transcribing with Whisper...",
        "bar": "35%",
        "opens": True,
    }


def test_the_pending_row_opens_its_progress_and_practice_numbers(pending) -> None:
    """Pressing the row opens #recordings/<id>: the progress notice, the take's pitch
    (198.4 Hz) and time in band (43.6 %) from its practice record with the caption, and
    placeholders for resonance and expressiveness. A progress event moves the panel's bar."""
    case = pending["saved_take_in_recordings"]
    assert case["hash"] == "#recordings/job-7"
    numbers = [["Pitch", "198 Hz"], ["Time in your band", "44%"]]
    assert case["pending"] == {
        "title": "Analyzing Free practice",
        "caption": "Transcribing, step 2 of 4",
        "bar": 35,
        "cells": numbers + PLACEHOLDERS,
        "note": STILL_RUNNING,
    }
    assert case["analyzing"]["caption"] == "Analyzing, step 3 of 4"
    assert case["analyzing"]["bar"] == 70


def test_a_pending_exercise_take_names_the_exercise_range_it_was_measured_against(pending) -> None:
    numbers = [["Pitch", "198 Hz"], ["Time in the target", "44%"]]
    assert pending["exercise_take_panel"] == numbers + PLACEHOLDERS


def test_the_panel_has_the_readings_back_and_its_row_is_marked_open(pending) -> None:
    """The phone header shows Back to Recordings, as a reading does, and the take's job
    row is the open row, also after a progress event rebuilds it."""
    case = pending["saved_take_in_recordings"]
    assert case["back"] == "Recordings"
    assert case["marked"] == ["job-7"]
    assert case["markedAfterProgress"] == ["job-7"]
    assert pending["failed_take_panel"]["afterBack"] == "#recordings"


def test_the_done_event_turns_the_panel_into_the_reading_and_the_row_into_the_recording(
    pending,
) -> None:
    after = pending["saved_take_in_recordings"]["afterDone"]
    assert after["panel"] is None
    # Recordings reads the session for its reading, and Practice for the saved take's card.
    assert after["sessions"] == ["job-7", "job-7"]
    assert after["readingShown"] is True
    assert after["rowAsJob"] is None
    assert after["recordingRow"] == "Free practice"


def test_a_take_without_a_band_shows_its_length_in_place_of_time_in_band(pending) -> None:
    assert pending["failed_take_panel"]["before"] == WAITING


def test_a_failed_analysis_shows_the_failure_and_drops_the_measuring_claims(pending) -> None:
    """The failure replaces the progress with the row's reason and Try again; the
    placeholders and the "replaces these" caption go, the Practice numbers stay."""
    failed = pending["failed_take_panel"]["failed"]
    assert failed["notice"] == [
        "error",
        "Couldn't finish Free practice",
        "Acoustic worker crashed.",
        ["Try again"],
    ]
    assert failed["bar"] is None
    assert failed["cells"] == NO_BAND
    assert failed["note"] == "From Practice."
    assert failed["back"] == "Recordings"


def test_practices_failed_notice_opens_the_takes_panel(pending) -> None:
    case = pending["failed_take_panel"]
    assert case["practice"] == [
        "error",
        "The full analysis failed",
        "Your practice summary is saved.",
        PRACTICE_ACTIONS,
    ]
    assert case["failed"]["practiceTarget"] == "#recordings/job-8"
    assert case["reopened"] == [
        "error",
        "Couldn't finish Free practice",
        "Acoustic worker crashed.",
        ["Try again"],
    ]


def test_try_again_keeps_the_take_adopted(pending) -> None:
    """Try again submits the job and the queue follows it as the Practice take again:
    its row opens its panel, and the panel shows the new run's progress."""
    retried = pending["failed_take_panel"]["retried"]
    # The Save submitted job-8 once; Try again submits it a second time.
    assert retried["submits"] == ["job-8", "job-8"]
    assert retried["row"] == QUEUED_ROW
    assert retried["panel"] == WAITING
    assert retried["streams"] == 2


def test_a_lost_stream_asks_the_status_and_follows_a_running_job_again(pending) -> None:
    """The status says transcribing: the row stays running, a second stream opens, and
    Practice's notice shows the step from the status. No failed row appears."""
    recovered = pending["lost_stream_recovers"]["recovered"]
    assert recovered["row"] == {
        "state": "analyzing",
        "name": "Free practice",
        "caption": "Analyzing",
        "bar": "0%",
        "opens": True,
    }
    assert recovered["failed"] is None
    assert recovered["streams"] == 2
    assert recovered["notice"] == [
        "progress",
        "Analyzing your take",
        "Transcribing, step 2 of 4",
        PRACTICE_ACTIONS,
    ]


def test_a_second_lost_stream_on_a_finished_job_ends_both_surfaces_as_done(pending) -> None:
    finished = pending["lost_stream_recovers"]["finished"]
    assert finished["row"] is None
    assert finished["failed"] is None
    assert finished["notice"] == [
        "finished",
        "The full reading is ready",
        None,
        ["Open in Recordings", "Dismiss"],
    ]


def test_an_unreadable_status_fails_the_row_and_practice_says_it_could_not_check(
    pending,
) -> None:
    case = pending["lost_stream_unreadable"]
    assert case["failed"] == [
        "Free practice",
        "Lost connection to the analyzer. Reload the page to see the result.",
    ]
    assert case["notice"] == [
        "warning",
        "Couldn't check the full analysis",
        "Your practice summary is saved. Reload to check the analysis in Recordings.",
        PRACTICE_ACTIONS,
    ]


@pytest.mark.parametrize(
    ("sequence", "row", "failed"),
    [
        ("failsAfterBack", None, ["Free practice", "Acoustic worker crashed."]),
        ("retriedAfterBack", QUEUED_ROW, None),
        ("backFromPractice", QUEUED_ROW, None),
    ],
)
def test_a_left_panel_stays_closed(pending, sequence, row, failed) -> None:
    """Back from the panel, then a failure or Try again on the take's row; or Practice and
    back to Recordings: Recordings is the library, the panel stays closed, and the take's
    row shows its state."""
    case = pending["left_panel_stays_closed"][sequence]
    assert case["page"] == "library"
    assert case["panel"] is False
    assert case["row"] == row
    assert case["failed"] == failed
