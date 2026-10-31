"""Behaviour tests for the Practice recap and its decision, Save and Discard, through jsdom.

``tests/web_golden/practice_recap_flow.mjs`` boots the real Practice surface, takes a
take to its recap and clicks Save or Discard. The application operations are recording
fakes, so each case reports what the user saw (saved note, recap, disabled controls,
save errors) and what was sent (held-job submit/delete, the practice record). Every
case runs in a fresh JSDOM.

Sibling: ``test_practice_flow_js.py`` covers the rest of the take lifecycle.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_web.practice_flow_harness import run_harness

pytestmark = pytest.mark.xdist_group(name="practice_recap_flow")


@pytest.fixture(scope="module")
def flow() -> dict[str, Any]:
    """Run every harness case once and return {case: observations}."""
    return run_harness("practice_recap_flow.mjs")


def test_stop_is_single_shot_and_the_recap_duration_freezes_at_the_click(flow) -> None:
    """The take ran 30 s before Stop; the stop round trip took 10 s more and a
    second Stop click reached the handler. One stop frame is sent and the
    recap's header reports 0:30, not 0:40."""
    case = flow["stop_and_recap"]
    assert case["stops"] == 1
    assert case["finishing"]["status"] == "Finishing…"
    assert case["finishing"]["stopDisabled"] is True
    assert case["recap"]["headline"] == "Free practice take, 0:30"


def test_stop_opens_the_recap_to_listen_and_rate_with_no_number_in_the_page(flow) -> None:
    """The recap replaces the gauges and holds one decision (Start stays
    disabled until Save or Discard). The transport names the take, says it is
    not saved yet and holds Discard and Save. The recap plays back the held
    take, asks for the rating and keeps every number from the take out of the
    page: what is left with a unit is the target line and the gauge's band edges."""
    case = flow["stop_and_recap"]
    recap = case["recap"]
    assert recap["recapShown"] is True
    assert recap["gaugesShown"] is False
    assert recap["startDisabled"] is True
    assert recap["selectDisabled"] is False
    assert recap["transportTitle"] == "Free practice take, 0:30"
    assert recap["status"] == "Not saved yet."
    assert recap["stats"] == []
    assert recap["recapDelta"] is None
    assert case["numbersInPage"] is False
    assert case["numbersInView"] == ["165\u2013255 Hz"]
    assert case["playLabel"] == "Play the take"
    assert case["audioCalls"] == [["job-1"]]
    assert case["audioSrc"] == "blob:job-1"
    assert case["question"] == "How close did that sound to the voice you're building?"
    # The scale's ends describe closeness to the user's own goal, not a gender.
    assert case["radios"] == [
        "1 of 5, Far from it",
        "2 of 5",
        "3 of 5",
        "4 of 5",
        "5 of 5, Very close",
    ]
    assert case["ends"] == ["Far from it", "Very close"]
    assert case["rating"] == {
        "caption": "Go with your first impression after listening.",
        "checked": [False] * 5,
        "gate": "Your ear goes first. The numbers follow once you've rated.",
        "skipShown": True,
    }
    assert case["skip"] == "Skip to the numbers"
    # Play is the only filled control: Discard and Save are both Secondary until the rating.
    assert case["actions"] == [
        ["Discard", "va-btn va-btn--secondary"],
        ["Save and analyze", "va-btn va-btn--secondary"],
    ]
    assert case["actionsInTransport"] is True
    assert case["transportRecap"] is True
    assert case["readOrder"] == ["listen", "rate"]


def test_a_rating_shows_the_numbers_under_the_rating_with_the_pitch_comparison(flow) -> None:
    """A 1:24 take with 52 s of voice, 17 of 25 scored seconds inside the
    165-255 Hz band and 8 above it, after three comparable takes rated 3, 3 and
    4, the newest at a 280 Hz median. The Rating keeps the 4 and its caption
    turns to the ear's history; the pitch moved into the band since that take."""
    case = flow["rating_reveals_the_numbers"]
    before = case["before"]
    assert before["recap"]["headline"] == "Free practice take, 1:24"
    assert before["numbersInPage"] is False
    assert before["recap"]["stats"] == []
    after = case["after"]
    assert after["rating"] == {
        "caption": "You heard your last three takes as 3, 3 and 4.",
        "checked": [False, False, False, True, False],
        "gate": None,
        "skipShown": False,
    }
    assert after["focused"] == "4 of 5"
    assert after["readOrder"] == ["listen", "rate", "numbers"]
    assert after["recap"]["stats"] == [
        "Pitch 200 Hz inside your band",
        "The median of the take, measured against your band, 165\u2013255 Hz.",
        "Time in your band 68 % of 0:52 voiced time",
        "Resonance \u2013 \u2013 \u2013 Hz Measured when you save and analyze.",
    ]
    assert after["recap"]["recapDelta"] == "Into your band since last time"
    # 17 of the 25 values with a pitch are inside the band, the other 8 over it.
    assert after["lane"] == {
        "heading": "Pitch through the take",
        "sentence": "Inside your band about half the time, over it for the rest.",
        "edges": ["255 Hz", "165 Hz"],
    }
    assert after["recap"]["primaryAction"] == ["Save and analyze"]


def test_another_choice_rates_the_take_again_and_save_keeps_the_new_rating(flow) -> None:
    case = flow["rating_reveals_the_numbers"]
    changed = case["changed"]
    assert changed["rating"]["checked"] == [False, False, False, False, True]
    assert changed["rating"]["caption"] == "You heard your last three takes as 3, 3 and 4."
    assert changed["focused"] == "5 of 5"
    assert changed["readOrder"] == ["listen", "rate", "numbers"]
    assert case["record"]["self_rating"] == 5
    assert case["record"]["percent_in_target"] == 68
    assert case["record"]["duration_seconds"] == 84
    assert case["submitted"] == [["job-1"]]


def test_skip_shows_the_numbers_and_saves_the_take_unrated(flow) -> None:
    case = flow["skip_reveals_the_numbers_unrated"]
    after = case["after"]
    assert after["rating"] == {
        "caption": "Go with your first impression after listening.",
        "checked": [False] * 5,
        "gate": None,
        "skipShown": False,
    }
    assert after["focused"] == "numbers"
    assert after["readOrder"] == ["listen", "rate", "numbers"]
    assert after["recap"]["stats"] == [
        "Pitch 200 Hz inside your band",
        "The median of the take, measured against your band, 165\u2013255 Hz.",
        "Time in your band 100 % of 0:04 voiced time",
        "Resonance \u2013 \u2013 \u2013 Hz Measured when you save and analyze.",
    ]
    assert after["recap"]["recapDelta"] == "Your first take with this band."
    assert after["lane"]["sentence"] == "Inside your band for most of the take."
    assert after["recap"]["primaryAction"] == ["Save and analyze"]
    assert case["record"]["self_rating"] is None


def test_discard_of_an_unsaved_take_asks_first_and_keep_it_keeps_the_take(flow) -> None:
    case = flow["discard_asks_first"]
    assert case["asked"] == {
        "title": "Discard this take?",
        "body": "It was never saved, so its recording and numbers are deleted for good.",
        "buttons": ["Keep it", "Discard the take"],
        "focused": "Keep it",
    }
    kept = case["kept"]
    assert kept["sheetOpen"] is False
    assert kept["deletes"] == []
    assert kept["recapShown"] is True
    assert kept["focused"] is True
    assert kept["numbersInPage"] is False
    assert case["deletes"] == [["job-1"]]
    assert case["records"] == []
    assert case["after"]["recapShown"] is False
    assert case["after"]["startDisabled"] is False


# ── save ───────────────────────────────────────────────────────────────────


def test_save_submits_the_held_take_and_links_the_record(flow) -> None:
    case = flow["save_linked"]
    assert case["submitted"] == [["job-1"]]
    record = case["record"]
    assert record["self_rating"] == 4
    assert record["feedback_mode"] == "guide"
    assert record["stage_kind"] is None
    assert record["plan_id"] is None
    assert (record["target_low"], record["target_high"]) == (165, 255)
    assert record["duration_seconds"] == 30
    saved = case["saved"]
    assert saved["savedNote"] == "Saved. Waiting for the analyzer to start… "
    assert case["link"] == {"text": "See it in Recordings →", "href": "#recordings"}
    assert saved["recapShown"] is False
    assert saved["gaugesShown"] is True
    assert saved["startDisabled"] is False
    assert saved["transportTime"] is None
    assert saved["transportTitle"] == "Ready"


def test_save_and_discard_lock_together_while_a_save_is_in_flight(flow) -> None:
    case = flow["save_linked"]
    assert case["inFlight"]["saveDisabled"] is True
    assert case["inFlight"]["discardDisabled"] is True
    assert case["sheetOpenedMidSave"] is False
    assert case["deletes"] == [], "a Discard click mid-save deleted the submitted take"


def test_a_linked_save_follows_the_analysis_and_refreshes_the_lists(flow) -> None:
    """The exhaustion/probe outcomes are covered in test_practice_watcher_js.py."""
    case = flow["save_linked"]
    assert case["watched"] == ["job-1"]
    assert case["noteAfterDone"] == "Saved — the full analysis is ready. "
    assert case["refreshes"] == {"studio": 1}


def test_the_saved_note_follows_the_analysis_job_events(flow) -> None:
    """After Save the note says the analysis is queued, then which phase it
    is in, then that it is ready or failed."""
    case = flow["save_follows_analysis"]
    assert case["browser"]["notes"] == [
        "Saved. Waiting for the analyzer to start… ",
        "Saved. Waiting for the analyzer to start… ",
        "Saved. Starting the analysis engine… ",
        "Saved. Analyzing the recording… ",
    ]
    assert case["browser"]["noteAfterDone"] == "Saved — the full analysis is ready. "
    assert case["failed"]["note"] == "Saved the summary — the full analysis failed. "


def test_start_during_the_analysis_says_the_take_waits_for_it(flow) -> None:
    """In the browser build live capture shares the acoustic worker with the
    analysis, so a Start pressed while it runs waits for it and says so,
    including through the client's own startup hints. Once the analysis
    has ended, or on the native server, Start says nothing about waiting."""
    wait = " The take will start when the running analysis finishes."
    browser = flow["save_follows_analysis"]["browser"]
    assert browser["waiting"] == "Requesting microphone…" + wait
    assert browser["clientHint"] == "Requesting microphone..." + wait
    assert browser["started"] == "The clock starts when you speak."
    assert browser["afterDoneStart"] == "Requesting microphone…"
    assert flow["save_follows_analysis"]["failed"]["startStatus"] == "Requesting microphone…"
    native = flow["save_follows_analysis"]["http"]
    assert native["waiting"] == "Requesting microphone…"
    assert native["clientHint"] == "Requesting microphone..."


def test_save_submit_outcomes_decide_the_session_link(flow) -> None:
    """Expired held jobs are reconstructed from the log and saved with a new analysis.
    The record is created before the held analysis is submitted, so a failed submit
    leaves the recap open for another Save."""
    outcomes = flow["save_submit_outcomes"]
    for name in ("not_found", "conflict_error"):
        assert outcomes[name]["after"]["savedNote"] == (
            "Saved. Waiting for the analyzer to start… "
        ), name
        assert outcomes[name]["watched"] == ["recovered-job"], name
    linked = outcomes["conflict_analyzing"]
    assert linked["after"]["savedNote"] == "Saved. Waiting for the analyzer to start… "
    assert linked["watched"] == ["job-9"]
    failed = outcomes["server_error"]
    assert failed["after"]["recapShown"] is True
    assert failed["after"]["saveDisabled"] is False
    assert failed["after"]["discardDisabled"] is False
    assert failed["after"]["saveError"] == "Couldn't save — check the server and try again."


def test_save_failures_report_beside_the_button_and_retry_with_the_same_record_id(flow) -> None:
    """A network failure says to retry; a 4xx says the server refused it.
    Both log at error severity and re-open the decision. Every attempt for
    one recap sends the same record_id (the server dedupes a retry whose
    first POST landed); the next take gets a new one, and its recap starts
    without the previous failure."""
    case = flow["save_retry_and_refusal"]
    network = case["networkFailure"]
    assert network["saveError"] == "Couldn't save — check the server and try again."
    assert (network["saveDisabled"], network["discardDisabled"]) == (False, False)
    assert network["recapShown"] is True
    assert case["refused"]["saveError"] == (
        "The server refused this session (HTTP 422) — it can't be saved as-is."
    )
    assert case["saved"]["savedNote"] == "Saved. Waiting for the analyzer to start… "
    assert len(case["errors"]) == 2
    assert all(message.startswith("Practice save failed") for message in case["errors"])
    ids = case["firstTakeIds"]
    assert len(ids) == 3 and len(set(ids)) == 1
    assert case["secondTakeId"] != ids[0]
    assert case["secondRecap"]["saveError"] is None
    assert case["secondRecap"]["saveDisabled"] is False


def test_a_save_refused_by_the_upgraded_browser_store_says_to_reload(flow) -> None:
    """The browser build has no server; a store error shows its own advice."""
    case = flow["save_after_another_tab_upgraded_the_store"]
    assert case["saveError"] == (
        "Couldn't save — Vocal Analyzer was updated in another tab. Reload this page to continue."
    )
    assert case["recapShown"] is True
    assert case["saveDisabled"] is False


def test_a_save_retried_after_the_record_write_failed_submits_the_take_once_in_the_browser_build(
    flow,
) -> None:
    """The first Save's record write fails before the held take is submitted. Save
    again writes the record linked to the held take and submits it, which the browser
    build then analyzes, so Discard is not the only way out of the recap."""
    case = flow["save_retry_after_the_record_write_failed"]
    assert case["failed"]["saveError"] == (
        "Couldn't save — Storage is full. Export recordings, then delete recordings"
        " or downloaded models to free space."
    )
    assert case["failed"]["recapShown"] is True
    held = case["heldJobId"]
    assert case["submitted"] == 1
    saved = case["saved"]
    assert saved["recapShown"] is False
    assert saved["saveError"] is None
    assert saved["savedNote"] == "Saved. Waiting for the analyzer to start… "
    assert case["watched"] == [held]
    assert case["deletes"] == []
    assert case["jobStatus"] == "done"


def test_save_records_the_exercise_as_it_was_when_the_take_stopped(flow) -> None:
    """The select re-enables while the recap is up; changing it before Save
    must not relabel the take. The record carries the exercise title, id and
    the on-contour adherence (3 of the 4 gate-accepted frames)."""
    record = flow["save_records_the_take_as_practiced"]["record"]
    assert record["exercise"] == "Warmup, straw hum"
    assert record["exercise_id"] == "sovte-warmup"
    assert record["exercise_adherence"] == 75


# ── discard ────────────────────────────────────────────────────────────────


def test_discard_deletes_the_held_take_and_clears_the_panel(flow) -> None:
    case = flow["discard_deletes_the_held_take"]
    assert case["deletes"] == [["job-1"]]
    assert case["records"] == []
    after = case["after"]
    assert after["recapShown"] is False
    assert after["gaugesShown"] is True
    assert after["startDisabled"] is False
    assert after["transportTime"] is None
    assert after["transportTitle"] == "Ready"


def test_the_recap_holds_a_lock_on_its_held_take_until_the_next_recap(flow) -> None:
    """Take recovery offers held takes whose recap lock is free, so the recap
    holds one for its take and lets it go when the next recap replaces it."""
    case = flow["recap_holds_a_lock_on_its_held_take"]
    assert case["firstRecap"] == ["vocal-held-recap:job-1"]
    assert case["secondRecap"] == ["vocal-held-recap:job-2"]


def test_a_failed_held_take_delete_keeps_the_recap_for_retry(flow) -> None:
    case = flow["discard_delete_failure"]
    assert case["after"]["saveError"] == "Couldn't discard — Error: 503"
    assert case["after"]["recapShown"] is True
    assert case["after"]["startDisabled"] is True
