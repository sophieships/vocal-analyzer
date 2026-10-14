"""Behaviour tests for the Practice take lifecycle, driven through jsdom.

``tests/web_golden/practice_flow.mjs`` boots the real Practice surface and
drives it the way a user and the realtime transport would: it clicks Start,
Stop, Save, Discard, the gauge and feedback pickers and the guided-ladder
controls, changes the exercise select, navigates between surfaces, and
delivers the realtime client's callbacks from a fake client. The application
operations Practice calls are recording fakes, so each case reports what the
user saw (status line, recap, notes, disabled controls) and what was sent
(start options, held-job submit/delete, the practice record, preference
patches). Every case runs in a fresh JSDOM.

Siblings: ``test_home_practice_dom.py`` renders the recap and live cockpit
from seeded state; ``test_practice_watcher_js.py`` covers the saved-analysis
watcher's reconnect and probe outcomes.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.xdist_group(name="practice_flow")

REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS_DIR = REPO_ROOT / "tests" / "web_golden"
HARNESS_ENTRYPOINT = HARNESS_DIR / "practice_flow.mjs"
HARNESS_NODE_MODULES = HARNESS_DIR / "node_modules"


def _require_runtime() -> None:
    """Require node + jsdom; skip locally, fail under VOCAL_REQUIRE_GOLDEN=1."""
    if shutil.which("node") is not None and HARNESS_NODE_MODULES.exists():
        return
    message = "node and tests/web_golden/node_modules (make web-golden-install) are required"
    if os.environ.get("VOCAL_REQUIRE_GOLDEN") == "1":
        raise AssertionError(f"VOCAL_REQUIRE_GOLDEN=1 but {message}")
    pytest.skip(message)


@pytest.fixture(scope="module")
def flow() -> dict[str, Any]:
    """Run every harness case once and return {case: observations}."""
    _require_runtime()
    proc = subprocess.run(
        ["node", str(HARNESS_ENTRYPOINT)],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=180,
        check=False,
    )
    if proc.returncode != 0 or proc.stderr.strip():
        raise AssertionError(
            f"practice_flow harness failed (rc={proc.returncode}).\n"
            f"--- stdout ---\n{proc.stdout[:2000]}\n--- stderr ---\n{proc.stderr}"
        )
    return json.loads(proc.stdout)


# ── starting a take ────────────────────────────────────────────────────────


def test_start_sends_the_full_exercise_definition_and_holds_the_take(flow) -> None:
    """The server rejects a bare exercise id, so the start config carries the
    picked exercise's full definition; the finalize request holds the WAV for
    the Save decision and names the session after the exercise. With or
    without an exercise, the take requests only the levels, pitch and
    resonance Practice reads, not the full metric set Studio's live config
    enables."""
    picked = flow["start_request_for_picked_exercise"]
    assert picked["exercise"]["id"] == "phrase-read"
    assert picked["exercise"]["targets"], "the definition's target contour must travel"
    assert picked["finalize"] == {"mode": "hold", "label": "Practice — Phrase — read a line"}
    assert picked["metrics"] == ["levels", "pitch", "resonance"]

    free = flow["start_request_for_free_practice"]
    assert free["hasExercise"] is False
    assert free["finalize"] == {"mode": "hold", "label": "Practice — free practice"}
    assert free["metrics"] == ["levels", "pitch", "resonance"]


def test_start_is_single_shot_and_locks_the_controls_through_startup(flow) -> None:
    """A second Start during the mic-permission/handshake window must not
    create a second realtime client; the exercise pick is locked from the
    click, and a programmatic change during startup is refused."""
    case = flow["startup_window"]
    assert case["idle"]["startDisabled"] is False
    assert case["clients"] == 1
    starting = case["starting"]
    assert starting["startDisabled"] is True
    assert starting["selectDisabled"] is True
    assert starting["stopDisabled"] is True
    assert case["refusedPick"] == {"value": "", "title": "Free practice"}
    running = case["running"]
    assert running["stopDisabled"] is False
    assert running["startDisabled"] is True
    assert running["selectDisabled"] is True
    assert case["entryDisabledWhileRunning"] is True


def test_a_double_tap_on_start_does_not_stop_the_take(flow) -> None:
    """Start turns into Stop in place once the take runs, so the second click
    of a double click on Start lands on Stop. That click is ignored; a single
    click stops the take."""
    case = flow["double_tap_on_start"]
    assert case["afterSecondTap"]["stops"] == 0
    assert case["afterSecondTap"]["status"] == "Listening…"
    assert case["afterSecondTap"]["stopDisabled"] is False
    assert case["laterStops"] == 1


def test_start_discloses_the_runtime_download_before_the_first_take(flow) -> None:
    """With the runtime not installed, Start shows the download size, where
    audio goes and what the measures are, and starts no take until the user
    agrees. Not now leaves Start usable; after agreeing, a later Start does not
    ask again."""
    case = flow["runtime_download_disclosure"]
    asked = case["asked"]
    assert "22 MB" in asked["text"]
    for measure in ("pitch", "resonance", "expressiveness"):
        assert measure in asked["text"]
    assert asked["focused"] == "Download and start"
    assert asked["clients"] == 0
    assert case["declined"] == {"notice": False, "clients": 0, "startDisabled": False}
    assert case["agreed"] == {"notice": False, "clients": 1, "startDisabled": True}
    assert case["again"] == {"notice": False, "clients": 2}
    assert case["checks"] == 2


def test_a_question_open_in_practice_does_not_hide_the_one_home_asks(flow) -> None:
    """A second Start while Practice asks adds no second notice. An upload on
    Home shows its own notice, and agreeing there starts both the upload and
    the Practice take that waited."""
    case = flow["runtime_download_asked_on_two_pages"]
    assert case["practiceNotices"] == 1
    assert case["beforeAgree"] == {"notices": 2, "homeShown": True, "uploads": 0}
    assert case["after"] == {"notices": 0, "uploads": 1, "clients": 1}


def test_start_with_the_runtime_installed_does_not_ask(flow) -> None:
    assert flow["installed_runtime_starts_without_asking"] == {"notice": False, "clients": 1}


def test_practice_owns_its_status_and_live_dot_once_running(flow) -> None:
    """Pre-start transport hints show in the status line; once the take runs,
    the client's Studio-preview wording no longer replaces "Listening…". The
    live dot is idle until the take starts."""
    case = flow["startup_window"]
    assert case["preAckStatus"] == "Requesting microphone permission…"
    assert case["running"]["status"] == "Listening…"
    assert case["statusAfterClientHint"] == "Listening…"
    assert case["idle"]["liveDotIdle"] is True
    assert case["starting"]["liveDotIdle"] is True
    assert case["running"]["liveDotIdle"] is False


def test_a_new_take_starts_every_counter_and_the_trace_fresh(flow) -> None:
    case = flow["new_take_starts_every_counter_fresh"]
    assert case["recap"]["cells"] != ["—", "—"]
    assert case["recapTrace"], "the finished take drew a trace"
    assert case["newTake"]["cells"] == ["—", "—"]
    assert case["newTakeTrace"] == ""
    assert case["newTake"]["gaugesShown"] is True


# ── stopping and the recap ─────────────────────────────────────────────────


def test_stop_is_single_shot_and_the_recap_duration_freezes_at_the_click(flow) -> None:
    """The take ran 30 s before Stop; the stop round trip took 10 s more and a
    second Stop click reached the handler. One stop frame is sent and the
    recap reports 0:30, not 0:40."""
    case = flow["stop_and_recap"]
    assert case["stops"] == 1
    assert case["finishing"]["status"] == "Finishing…"
    assert case["finishing"]["stopDisabled"] is True
    assert case["recap"]["headline"].startswith("0:30 practiced")


def test_stop_opens_the_recap_in_place_of_the_gauges(flow) -> None:
    """The recap replaces the gauges, holds one decision (Start stays disabled
    until Save or Discard), plays back the held take, keeps the numbers
    blurred until rated, and reads listen → rate → numbers → act."""
    case = flow["stop_and_recap"]
    recap = case["recap"]
    assert recap["recapShown"] is True
    assert recap["gaugesShown"] is False
    assert recap["startDisabled"] is True
    assert recap["selectDisabled"] is False
    assert recap["liveDotIdle"] is True
    assert recap["status"] == "Stopped."
    assert recap["saveShown"] is True
    assert case["audioCalls"] == [["job-1"]]
    assert case["audioSrc"] == "blob:job-1"
    assert case["numbersBlurred"] is True
    assert case["readOrder"] == ["listen", "rate", "numbers", "actions"]
    # The scale's ends describe closeness to the user's own goal, not a gender.
    assert case["ratingScale"] == ["not yet", "1", "2", "3", "4", "5", "close"]
    assert flow["save_linked"]["rated"]["numbersBlurred"] is False


def test_a_poor_take_says_why_and_offers_try_again(flow) -> None:
    """A mostly silent take and a clipped take each get a one-sentence reason
    and Try again as the primary action, with Save still offered; a good take
    gets neither; an empty take keeps Discard as its only exit."""
    case = flow["poor_take_recaps"]
    silent, clipped, fine, empty = case["silent"], case["clipped"], case["fine"], case["empty"]
    assert silent["takeQualityNote"] == "Mostly silence: only 13% of the take had voice."
    assert clipped["takeQualityNote"] == (
        "The microphone clipped for 6.0% of the take; move it back or lower the gain."
    )
    for poor in (silent, clipped):
        assert poor["primaryAction"] == ["Try again"]
        assert poor["saveShown"] is True
    assert fine["takeQualityNote"] is None
    assert fine["tryAgainShown"] is False
    assert fine["primaryAction"] == ["Save and analyze"]
    assert empty["takeQualityNote"] == "No voice was picked up in this take."
    assert empty["saveShown"] is False
    assert empty["tryAgainShown"] is False
    assert empty["primaryAction"] == ["Discard"]


def test_a_connection_drop_after_voice_keeps_the_take(flow) -> None:
    """The recap is computed from packets already streamed, so a mid-take
    error finishes into the recap with Save offered; with no held job the
    record saves without a session link and nothing is submitted."""
    case = flow["connection_drop_after_voice_keeps_the_take"]
    recap = case["recap"]
    assert recap["recapShown"] is True
    assert recap["saveShown"] is True
    assert recap["status"] == "Connection lost. The take was kept — save or discard it."
    assert case["submitted"] == []
    assert case["record"]["session_id"] is None


def test_an_interrupted_take_keeps_its_audio_and_says_why(flow) -> None:
    """A capture that ended early (here the duration limit) still saved the audio
    recorded so far as the held take: the recap opens with the reason, and Save
    submits that held job and links the record to it."""
    case = flow["interrupted_take_is_kept_with_its_notice"]
    recap = case["recap"]
    assert recap["recapShown"] is True
    assert recap["saveShown"] is True
    assert recap["status"] == (
        "Recording reached the 10-minute limit."
        " The take up to that point was kept — save or discard it."
    )
    assert case["submitted"] == [["job-7"]]
    assert case["record"]["session_id"] == "job-7"


def test_a_take_that_could_not_be_saved_is_offered_for_download(flow) -> None:
    """When the audio could not be stored, onError hands the take back: the
    message is shown with a download button that saves exactly that file, and
    nothing claims the take was kept. After voice the recap still opens; before
    any voice the transport resets."""
    message = (
        "The recording could not be saved. Browser storage is full. Download the take to keep it."
    )
    case = flow["unsaved_take_is_offered_for_download"]
    for name, recap_shown in (("afterVoice", True), ("beforeVoice", False)):
        branch = case[name]
        assert branch["after"]["recapShown"] is recap_shown, name
        assert branch["after"]["startDisabled"] is recap_shown, name
        assert branch["after"]["status"] == message + " Download the take", name
        assert branch["buttons"] == ["Download the take"], name
        assert branch["downloads"] == [
            {
                "size": 44 + 32000 * 2,
                "type": "audio/wav",
                "href": "blob:take",
                "filename": "realtime-session.wav",
            }
        ], name
        assert branch["submitted"] == [], name


def test_an_error_before_any_voice_resets_the_transport(flow) -> None:
    after = flow["error_before_voice_resets"]["after"]
    assert after["recapShown"] is False
    assert after["status"] == "Microphone disconnected."
    assert after["startDisabled"] is False
    assert after["stopDisabled"] is True
    assert after["liveDotIdle"] is True


def test_the_voicing_onset_frame_never_reaches_the_take(flow) -> None:
    """Isolated single voiced frames are onsets the gate refuses: no voiced
    time, no median, and no Save for a take that only contained them. The
    gate re-arms for each take, so a take that ended voiced does not let the
    next take's first frame through."""
    for name in ("onset_frame_is_gated_from_the_take", "voicing_gate_rearms_for_each_take"):
        recap = flow[name]["recap"]
        assert recap["saveShown"] is False, name
        assert recap["headline"].endswith("0% pitch in the target band"), name
    stats = flow["onset_frame_is_gated_from_the_take"]["stats"]
    assert "—median pitch" in stats
    assert "0:00voiced time" in stats


def test_an_ambiguous_pitch_frame_still_moves_the_gauge(flow) -> None:
    """Ambiguous frames are kept out of scoring (see
    test_practice_ambiguous_pitch_is_absent_from_recap_scoring) but the gauge
    still reads the contextual pitch instead of freezing."""
    case = flow["ambiguous_pitch_holds_the_gauge"]
    assert case["before"] == "200"
    assert case["afterAmbiguous"] not in ("—", case["before"])


def test_a_live_repaint_with_unchanged_inputs_mutates_nothing(flow) -> None:
    """With both gauges and an exercise contour live, repainting the cockpit
    from the same packet state writes nothing to the DOM; once the clock
    advances, the repaint writes the new duration."""
    case = flow["unchanged_live_repaint_writes_nothing"]
    assert case["gauges"] == 2
    assert case["contourActive"] is True
    assert case["unchanged"] == 0
    assert (case["durationBefore"], case["durationAfter"]) == ("0:00", "0:02")
    assert case["afterClockTick"] > 0


# ── save ───────────────────────────────────────────────────────────────────


def test_save_submits_the_held_take_and_links_the_record(flow) -> None:
    case = flow["save_linked"]
    assert case["submitted"] == [["job-1"]]
    record = case["record"]
    assert record["session_id"] == "job-1"
    assert record["self_rating"] == 4
    assert record["feedback_mode"] == "guide"
    assert record["stage_kind"] is None
    assert record["plan_id"] is None
    assert (record["target_low"], record["target_high"]) == (165, 255)
    assert record["duration_seconds"] == 30
    saved = case["saved"]
    assert saved["savedNote"] == "Saved. Waiting for the analyzer to start… "
    assert case["link"] == {"text": "View it on Home →", "href": "#home"}
    assert saved["recapShown"] is False
    assert saved["gaugesShown"] is True
    assert saved["startDisabled"] is False
    assert saved["cells"] == ["—", "—"]


def test_save_and_discard_lock_together_while_a_save_is_in_flight(flow) -> None:
    case = flow["save_linked"]
    assert case["inFlight"]["saveDisabled"] is True
    assert case["inFlight"]["discardDisabled"] is True
    assert case["deletes"] == [], "a Discard click mid-save deleted the submitted take"


def test_a_linked_save_follows_the_analysis_and_refreshes_the_lists(flow) -> None:
    """The exhaustion/probe outcomes are covered in test_practice_watcher_js.py."""
    case = flow["save_linked"]
    assert case["watched"] == ["job-1"]
    assert case["noteAfterDone"] == "Saved — the full analysis is ready. "
    assert case["refreshes"] == {"home": 1, "studio": 1}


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
    assert browser["started"] == "Listening…"
    assert browser["afterDoneStart"] == "Requesting microphone…"
    assert flow["save_follows_analysis"]["failed"]["startStatus"] == "Requesting microphone…"
    native = flow["save_follows_analysis"]["http"]
    assert native["waiting"] == "Requesting microphone…"
    assert native["clientHint"] == "Requesting microphone..."


def test_save_submit_outcomes_decide_the_session_link(flow) -> None:
    """404 or a 409 on an errored job: the audio expired, the record saves
    without a session link. A 409 on a job already analyzing: linked. Any
    other failure keeps the recap for a retry and writes no record."""
    outcomes = flow["save_submit_outcomes"]
    expired_note = "Saved the summary — the take's audio had expired, so no full analysis. "
    for name in ("not_found", "conflict_error"):
        assert outcomes[name]["recordSessionId"] is None, name
        assert outcomes[name]["after"]["savedNote"] == expired_note, name
        assert outcomes[name]["watched"] == [], name
    linked = outcomes["conflict_analyzing"]
    assert linked["recordSessionId"] == "job-9"
    assert linked["after"]["savedNote"] == "Saved. Waiting for the analyzer to start… "
    assert linked["watched"] == ["job-9"]
    failed = outcomes["server_error"]
    assert failed["recordSessionId"] == "no record"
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


def test_a_save_retried_after_the_analysis_started_links_it_in_the_browser_build(flow) -> None:
    """The first Save submits the held take, which the browser build then
    analyzes, and its record write fails. Save again finds the take already
    submitted and saves the record linked to that analysis, so Discard is not
    the only way out of the recap."""
    case = flow["save_retry_after_the_analysis_started"]
    assert case["failed"]["saveError"] == (
        "Couldn't save — Storage is full. Export recordings, then delete recordings"
        " or downloaded models to free space."
    )
    assert case["failed"]["recapShown"] is True
    held = case["heldJobId"]
    assert case["submitted"] == 2
    assert case["recordSessionIds"] == [held, held]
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
    assert record["exercise"] == "Phrase — read a line"
    assert record["exercise_id"] == "phrase-read"
    assert record["exercise_adherence"] == 75


def test_a_resonance_exercise_scores_against_its_dispersion_range(flow) -> None:
    """A formant-dispersion exercise scores the dispersion samples against the
    exercise's own band (1100 Hz ± 90: four of five inside), labels the
    recap as live resonance, and counts every resonance frame toward
    adherence (the pitch voicing gate does not drop resonance scores)."""
    case = flow["resonance_exercise_scores_against_its_dispersion_range"]
    assert case["headline"] == "0:10 practiced · 80% live resonance in the target band"
    assert "80%live resonance in the target band" in case["stats"]
    assert "80%exercise adherence" in case["stats"]
    assert not any(stat.endswith("pitch in the target band") for stat in case["stats"])


# ── discard ────────────────────────────────────────────────────────────────


def test_discard_deletes_the_held_take_and_clears_the_panel(flow) -> None:
    case = flow["discard_deletes_the_held_take"]
    assert case["deletes"] == [["job-1"]]
    assert case["records"] == []
    after = case["after"]
    assert after["recapShown"] is False
    assert after["gaugesShown"] is True
    assert after["startDisabled"] is False
    assert after["cells"] == ["—", "—"]


def test_the_recap_holds_a_lock_on_its_held_take_until_the_next_recap(flow) -> None:
    """Take recovery offers held takes whose recap lock is free, so the recap
    holds one for its take and lets it go when the next recap replaces it."""
    case = flow["recap_holds_a_lock_on_its_held_take"]
    assert case["firstRecap"] == ["vocal-held-recap:job-1"]
    assert case["secondRecap"] == ["vocal-held-recap:job-2"]


def test_a_failed_held_take_delete_is_logged_and_does_not_block_the_next_take(flow) -> None:
    case = flow["discard_delete_failure_is_logged"]
    assert case["errors"] == ["Practice discard failed to delete the held take Error: 503"]
    assert case["after"]["startDisabled"] is False


# ── leaving the surface and stale clients ──────────────────────────────────


def test_leaving_mid_take_stops_it_and_the_recap_waits(flow) -> None:
    case = flow["leave_mid_take_stops_and_keeps_the_recap"]
    assert case["stops"] == 1
    after = case["after"]
    assert after["recapShown"] is True
    assert after["headline"].startswith("0:12 practiced")
    assert after["saveShown"] is True


def test_leaving_during_startup_cancels_on_every_terminal(flow) -> None:
    """A leave before the started ack cancels: a racing ack does not arm the
    take, and whichever terminal arrives (stop with a minted job, discard, or
    the too-short error) resets with the cancel copy and no recap. A minted
    job is deleted."""
    for name, case in flow["leave_during_startup_cancels"].items():
        assert case["stops"] == 1, name
        assert case["afterAck"]["status"] != "Listening…", name
        assert case["afterAck"]["stopDisabled"] is True, name
        after = case["after"]
        assert after["status"] == "Practice take cancelled.", name
        assert after["recapShown"] is False, name
        assert after["startDisabled"] is False, name
    assert flow["leave_during_startup_cancels"]["stopped"]["deletes"] == [["job-5"]]
    assert flow["leave_during_startup_cancels"]["discarded"]["deletes"] == []


def test_an_abandoned_clients_late_terminals_cannot_touch_a_newer_take(flow) -> None:
    """The abandoned startup's start rejection, error, stop, discard and status
    all land after a newer take is running: the newer take keeps running and
    its Stop still reaches its own client."""
    case = flow["stale_client_cannot_reset_a_newer_take"]
    after = case["afterStale"]
    assert after["status"] == "Listening…"
    assert after["stopDisabled"] is False
    assert after["recapShown"] is False
    assert case["deletes"] == []
    assert case["clients"] == 2
    assert case["secondStops"] == 1


# ── target bands ───────────────────────────────────────────────────────────


def test_a_first_visit_asks_for_a_goal_before_showing_any_target(flow) -> None:
    """With no goal profile chosen, Practice shows the question and every
    profile in place of the cockpit; the pick is saved through updateConfig,
    the cockpit then shows that profile's targets, and a revisit does not
    ask again."""
    case = flow["first_visit_asks_for_a_goal"]
    assert case["asking"] == {
        "asked": True,
        "mainShown": False,
        "barShown": False,
        "heading": "Choose your goal",
        "buttons": [
            "Feminine reference",
            "Masculine reference",
            "Androgynous reference",
            "Tracking only (no target)",
        ],
    }
    assert case["saving"] == {
        "asked": True,
        "mainShown": False,
        "barShown": False,
        "disabled": True,
    }
    assert case["updates"] == [[{"goal_profile": "masculine_reference"}]]
    assert case["chosen"] == {
        "asked": False,
        "mainShown": True,
        "barShown": True,
        "targetText": "165\u2013255 Hz",
        "provenance": "from your masculine reference profile",
    }
    assert case["revisit"] == {"asked": False, "mainShown": True, "barShown": True}


def test_a_failed_goal_save_keeps_asking_and_says_so(flow) -> None:
    case = flow["a_failed_goal_save_asks_again"]
    assert case == {
        "asked": True,
        "mainShown": False,
        "error": "Couldn't save your goal \u2014 try again.",
        "disabled": False,
        "warned": True,
    }


def test_goals_that_fail_to_load_say_so_and_keep_the_cockpit_hidden(flow) -> None:
    assert flow["unloadable_goals_say_so"] == {
        "asked": True,
        "mainShown": False,
        "error": "Couldn't load the goals \u2014 reload the page to try again.",
        "warned": True,
    }


def test_a_goal_chosen_in_page_shows_that_goals_cues_without_a_reload(flow) -> None:
    """Choosing a goal refetches the exercise list, so the cue and the plan
    follow the new goal at once, and the list requested before the choice
    cannot bring the old goal's cues back when it answers late."""
    masculine = {
        "cue": "Let it go warm and dark.",
        "plan": "Bright & steady \u2014 today leans darker.",
        "options": 4,
    }
    assert flow["a_goal_chosen_in_page_brings_its_cues"] == {
        "chosen": masculine,
        "afterStaleReply": masculine,
        "requests": 2,
    }


def test_a_goal_saved_in_settings_shows_that_goals_cues_on_return_to_practice(flow) -> None:
    """Saving a different base profile in Settings and returning to Practice in
    the same page refetches the exercise list, so the cue and the plan follow
    the saved goal without a reload."""
    assert flow["a_goal_saved_in_settings_brings_its_cues"] == {
        "before": {
            "cue": "Keep it bright.",
            "plan": "Bright & steady \u2014 today leans brighter.",
        },
        "after": {
            "cue": "Let it go warm and dark.",
            "plan": "Bright & steady \u2014 today leans darker.",
        },
        "requests": 2,
    }


def test_a_goal_saved_in_settings_waits_for_the_take_to_end(flow) -> None:
    """A take still finishing when Practice is shown again keeps the old
    goal's list and the picked exercise; once the take ends the list for the
    saved goal replaces it, the picked exercise shows its new cue, and the
    recap still names the exercise the take practiced."""
    assert flow["a_goal_saved_in_settings_waits_for_the_take"] == {
        "finishing": {"cue": "Keep it bright.", "exercise": "resonance-target", "requests": 1},
        "ended": {"cue": "Let it go warm and dark.", "requests": 2},
        "recapExercise": "Resonance Target",
    }


def test_a_chosen_goal_is_not_asked_for(flow) -> None:
    assert flow["a_chosen_goal_is_not_asked_again"] == {"asked": False, "mainShown": True}


def test_practice_and_home_paint_the_profile_targets_without_the_runtime(flow) -> None:
    """The browser build starts with no goal chosen, so Practice asks first;
    picking the catalog's profile saves it in the browser store and paints
    its targets."""
    case = flow["targets_paint_without_the_runtime"]
    catalog = json.loads((REPO_ROOT / "web/app/application/catalog.json").read_text())
    goal = catalog["config"]["goal_profile"]
    bands = next(p for p in catalog["profiles"]["profiles"] if p["key"] == goal)["target_bands"]

    pitch, resonance = bands["pitch"], bands["resonance"]
    assert (case["practice"]["asked"], case["practice"]["chosen"]) == (True, True)
    assert case["practice"]["targetText"] == f"{pitch['low']}\u2013{pitch['high']} Hz"
    assert case["practice"]["resTargetText"] == f"{resonance['low']}\u2013{resonance['high']} Hz"
    assert case["practice"]["exercises"] == len(catalog["exercises"][goal]["items"])
    assert case["homeTargets"] == bands
    assert case["runtimeCalls"] == []


def test_saved_recordings_without_the_runtime_ask_before_practice_downloads_it(flow) -> None:
    """With recordings on the device (a backup import) and no runtime, opening
    Practice asks before the exercise list downloads the runtime. Start asks
    the same question, now naming the take. "Not now" builds nothing and
    leaves free practice; agreeing at Start builds the list from the saved
    recording and starts the take."""
    case = flow["saved_recordings_ask_before_practice_downloads_the_runtime"]
    assert case["opened"] == {
        "notice": True,
        "buttons": ["Download and practice", "Not now"],
        "libraries": [],
        "exercises": 0,
    }
    assert case["startAsked"] == {
        "notices": 1,
        "buttons": ["Download and start", "Not now"],
        "clients": 0,
    }
    assert case["declined"] == {"notice": False, "libraries": [], "exercises": 0, "clients": 0}
    assert case["agreed"] == {"libraries": [1], "exercises": 4, "clients": 1}


def test_the_loader_holds_until_targets_settle_and_revisits_skip_it(flow) -> None:
    case = flow["loader_holds_until_targets_settle"]
    holding = case["holding"]
    assert holding["loaderShown"] is True
    assert holding["loaderDisplay"] == "flex"
    assert holding["loaderRole"] == "status"
    assert holding["loaderLabel"] == "Loading your practice targets"
    assert (holding["mainShown"], holding["barShown"]) == (False, False)
    assert holding["targetText"] == "—"
    revealed = case["revealed"]
    assert (revealed["loaderShown"], revealed["mainShown"], revealed["barShown"]) == (
        False,
        True,
        True,
    )
    assert revealed["targetText"] == "165\u2013255 Hz"
    assert case["revisit"] == {"loaderShown": False, "mainShown": True}

    hung = flow["loader_safety_timer_reveals_a_hung_load"]
    assert hung["before"] is False
    assert (hung["after"], hung["loaderShown"]) == (True, False)


def test_a_failed_target_refresh_keeps_the_last_band_and_says_so(flow) -> None:
    case = flow["target_refresh_failure_keeps_the_last_band"]
    assert case["loaded"]["targetText"] == "165\u2013255 Hz"
    assert case["after"]["targetText"] == "165\u2013255 Hz"
    assert case["after"]["resTargetText"] == "1175\u20131300 Hz"
    assert case["after"]["status"] == (
        "Couldn't refresh your target band — scoring against the last loaded band."
    )
    assert any("Practice target load failed" in w for w in case["warnings"])


def test_a_failed_first_target_load_runs_the_take_unscored_and_says_why(flow) -> None:
    case = flow["target_first_load_failure"]
    assert case["after"]["targetText"] == "Couldn't load"
    assert case["after"]["status"] == (
        "Couldn't load your target band — this take won't score pitch against a band."
    )
    assert case["gauge"]["edgesHidden"] is True
    assert "couldn't be loaded" in case["recap"]["recapDelta"]
    assert case["record"] == {"target_low": None, "target_high": None, "percent_in_target": None}


def test_a_tracking_only_profile_never_scores_against_a_phantom_band(flow) -> None:
    case = flow["tracking_only_profile"]
    assert case["idle"]["targetText"] == "Not targeted"
    assert case["idle"]["resTargetText"] == "Not targeted"
    assert case["gauge"]["edgesHidden"] is True
    assert case["recap"]["headline"] == "0:30 practiced"
    assert case["recap"]["recapDelta"].startswith("No pitch band is targeted")
    assert case["record"] == {
        "target_low": None,
        "target_high": None,
        "percent_in_target": None,
        "median_pitch_hz": 200,
    }


def test_a_take_keeps_the_bands_it_started_with_until_it_resolves(flow) -> None:
    """A targets refresh that resolves mid-take moves the profile band to
    300-400 Hz. The take keeps scoring and showing 165-255 through the recap;
    Discard hands the aside back to the refreshed band. A startup that fails
    before a recap also hands it back."""
    case = flow["take_keeps_its_bands_until_resolved"]
    assert case["midTake"]["targetText"] == "165\u2013255 Hz"
    assert case["afterSinging"]["cells"][1] == "100%"
    assert case["recap"]["targetText"] == "165\u2013255 Hz"
    assert case["recap"]["headline"].endswith("100% pitch in the target band")
    assert case["afterDiscard"]["targetText"] == "300\u2013400 Hz"

    failed = flow["failed_startup_thaws_the_bands"]
    assert failed == {"midTake": "165\u2013255 Hz", "afterReset": "300\u2013400 Hz"}


def test_band_provenance_follows_settings_overrides(flow) -> None:
    case = flow["provenance_follows_overrides"]
    assert case["profile"] == ["from your feminine reference profile"] * 2
    assert case["overridden"] == ["your custom band", "from your feminine reference profile"]
    assert case["editLinks"] == ["#settings", "#settings"]


# ── gauges ─────────────────────────────────────────────────────────────────


def test_the_gauge_picker_persists_through_the_practice_layout(flow) -> None:
    case = flow["gauge_picker_persists_the_choice"]
    assert case["initial"] == ["Live pitch"]
    assert case["resonance"]["gauges"] == ["Live resonance · dispersion"]
    assert case["resonance"]["pressed"] == "true"
    assert case["both"] == ["Live pitch", "Live resonance · dispersion"]
    rings = [
        [b for b in patch["layout"]["practice"] if b["type"] == "ring"] for patch in case["patches"]
    ]
    assert [ring[0]["fields"] for ring in rings] == [
        ["formant_dispersion"],
        ["f0", "formant_dispersion"],
    ]
    # The session cells score pitch whichever gauges show: live resonance is
    # not scored against the offline band.
    assert case["initialLabels"] == ["time in pitch band", "pitch in the target band"]
    assert case["resonance"]["labels"] == ["time in pitch band", "pitch in the target band"]


def test_a_gauge_click_before_preferences_load_still_lands_and_persists(flow) -> None:
    case = flow["gauge_click_before_preferences_load"]
    assert case["beforeLoad"] == ["Live resonance · dispersion"]
    assert len(case["patches"]) == 1
    assert case["afterLoad"] == ["Live resonance · dispersion"]


def test_gauges_label_their_band_edges_and_round_resonance(flow) -> None:
    """The pitch gauge shows its band edges from the loaded targets; the live
    resonance numeral rounds to 10 Hz; with both gauges the session cells
    score pitch only."""
    case = flow["resonance_readouts"]
    pitch, _ = case["idle"]
    assert (pitch["lo"], pitch["hi"], pitch["edgesHidden"]) == ("165", "255", False)
    assert case["aside"] == "1175\u20131300 Hz"
    live_pitch, live_resonance = case["liveHz"]
    assert live_pitch["numeral"] == "200"
    assert (live_resonance["numeral"], live_resonance["unit"]) == ("1230", "Hz")
    assert live_resonance["spoken"].startswith("Live resonance · dispersion 1230 Hz")
    assert case["liveCells"]["labels"] == ["time in pitch band", "pitch in the target band"]
    assert case["liveCells"]["cells"][1] == "100%"


def test_live_resonance_is_never_judged_against_the_offline_band(flow) -> None:
    """A resonance band is targeted (1175-1300 Hz) and the settled live value
    (1230 Hz) sits inside it, yet the resonance gauge draws no target arc or
    edge numerals and gives no in/near/out verdict, on screen or spoken, while
    the pitch gauge keeps its band and verdict. The page says once why."""
    case = flow["resonance_readouts"]
    idle_pitch, idle_resonance = case["idle"]
    live_pitch, live_resonance = case["liveHz"]
    assert idle_pitch["targetArc"] != ""
    for gauge in (idle_resonance, live_resonance):
        assert gauge["targetArc"] == ""
        assert gauge["edgesHidden"] is True
    assert live_resonance["pill"] == "Live"
    assert live_resonance["spoken"].endswith(", live")
    assert live_pitch["pill"] != "Live"
    assert not live_pitch["spoken"].endswith(", live")
    assert case["notComparableMentions"] == 1


def test_the_resonance_display_unit_switches_live_to_vtl_cm(flow) -> None:
    """Flipping display.resonance_unit re-renders the numeral, unit, spoken
    readout and aside in derived VTL cm (17500 / Hz, one decimal), without
    rebuilding the gauges."""
    case = flow["resonance_readouts"]
    _, resonance = case["liveCm"]
    assert (resonance["numeral"], resonance["unit"]) == ("14.2", "cm")
    assert resonance["spoken"].startswith("Live resonance · dispersion 14.2 cm")
    assert case["asideCm"] == "13.5\u201314.9 cm"


def test_each_gauge_has_an_info_tooltip(flow) -> None:
    for gauge in flow["gauge_info_tooltips"]:
        assert gauge["buttonLabel"] == f"About the {gauge['title']} gauge"
        assert gauge["tipRole"] == "tooltip"
        assert gauge["tipText"]


# ── feedback modes ─────────────────────────────────────────────────────────


def test_the_feedback_mode_persists_only_its_own_field(flow) -> None:
    case = flow["feedback_mode_persists_per_field"]
    assert case["label"] == "Feedback"
    assert case["dataFb"] == "blind"
    assert case["pressed"] == "true"
    assert case["patches"] == [{"surface_display": {"practice": {"feedback_mode": "blind"}}}]


def test_a_manually_picked_carryover_exercise_practices_and_records_blind(flow) -> None:
    case = flow["manual_carryover_pick_practices_blind"]
    assert case["picked"] == {"dataFb": "blind", "blindPressed": "true"}
    assert case["record"] == {"feedback_mode": "blind", "stage_kind": None, "plan_id": None}


# ── exercises and the guided ladder ────────────────────────────────────────


def test_a_failed_exercise_list_retries_on_the_next_visit(flow) -> None:
    case = flow["exercise_list_failure_retries_on_revisit"]
    assert case["afterFailure"] == [""]
    assert case["afterRetry"] == [
        "",
        "sovte-warmup",
        "resonance-target",
        "phrase-read",
        "carryover-prompt",
    ]
    assert case["attempts"] == 2, "a loaded list must not be fetched again"
    assert any("free practice only until it loads" in w for w in case["warnings"])


def test_the_rail_describes_the_selected_exercise(flow) -> None:
    case = flow["rail_describes_the_selected_exercise"]
    assert case["free"] == {
        "title": "Free practice",
        "copy": "Speak naturally inside your target band — no script, no set exercise.",
        "cueShown": False,
    }
    assert case["picked"] == {
        "title": "Phrase — read a line",
        "copy": "Read the line, lifting into the last word.",
        "cue": "Read it warmly.",
        "cueShown": True,
    }
    # Only drill and phrase exercises get a live contour strip.
    assert case["contourShown"] == {
        "sovte-warmup": False,
        "resonance-target": True,
        "carryover-prompt": False,
        "phrase-read": True,
    }


def test_the_guided_ladder_steps_exits_and_drops_to_free_on_a_divergent_pick(flow) -> None:
    case = flow["guided_ladder_navigation"]
    assert case["free"]["selectShown"] is True
    assert case["free"]["stepperShown"] is False
    entered = case["entered"]
    assert (entered["selectShown"], entered["stepperShown"]) == (False, True)
    assert entered["label"] == "1/4 · Warmup — straw hum"
    assert entered["exercise"] == "sovte-warmup"
    assert entered["prevDisabled"] is True
    assert case["next"]["label"] == "2/4 · Resonance Target"
    assert case["next"]["exercise"] == "resonance-target"
    assert case["prev"]["label"] == "1/4 · Warmup — straw hum"
    exited = case["exited"]
    assert (exited["selectShown"], exited["stepperShown"], exited["exercise"]) == (True, False, "")
    divergent = case["divergentPick"]
    assert (divergent["selectShown"], divergent["stepperShown"]) == (True, False)
    assert divergent["exercise"] == "carryover-prompt"


def test_the_guided_ladder_locks_during_a_take_and_advances_on_resolution(flow) -> None:
    """The rail is read-only while a take runs or a recap decision pends (a
    pick mid-recap does not move the rung either); a saved take records its
    stage and plan and advances; Discard never completes the rung, Try again
    deletes the take and starts a new one on the same rung, and only Save
    advances; the last rung announces completion."""
    case = flow["guided_ladder_take_lifecycle"]
    assert case["running"] == {"next": True, "exit": True}
    assert case["recapLocked"] == {"next": True, "exit": True, "saveHintShown": True}
    assert case["labelAfterLockedClick"] == "1/4 · Warmup — straw hum"
    assert case["labelAfterRecapPick"] == "1/4 · Warmup — straw hum"
    assert case["record"]["stage_kind"] == "warmup"
    assert case["record"]["plan_id"] == "guided-bright"
    assert case["record"]["exercise_id"] == "sovte-warmup"
    assert case["afterSave"] == "2/4 · Resonance Target"
    assert case["emptySaveShown"] is False
    assert case["afterEmptyDiscard"] == "2/4 · Resonance Target"
    assert case["afterRealDiscard"] == "2/4 · Resonance Target"
    assert case["afterTryAgain"]["label"] == "2/4 · Resonance Target"
    assert case["afterTryAgain"]["newTake"] is True
    assert case["afterTryAgain"]["deleted"][-1] == "job-6"
    assert case["afterSaveAfterRetry"] == "3/4 · Phrase — read a line"
    assert case["completeContext"].startswith("Session complete — every stage is done.")
    assert case["completeEntryTitle"] == "Bright & steady · complete ✓"


# ── hear the target ────────────────────────────────────────────────────────


def _vowels(*, pressed: str, disabled: bool) -> list[dict]:
    return [
        {"label": label, "pressed": "true" if label == pressed else "false", "disabled": disabled}
        for label in ("ah", "ee", "oo")
    ]


def test_hear_the_target_renders_the_picked_vowel_and_is_locked_during_a_take(flow) -> None:
    """With the synthesizer installed and both bands set, the aside offers
    ah/ee/oo and one player. Opening Practice renders "ah"; picking "ee"
    renders it and releases the previous audio. From Start until the take
    ends the picker is disabled, the player is hidden and paused, and the
    reason reads "Stop the take first"; the recap re-enables it without a new
    render."""
    case = flow["hear_the_target_renders_each_vowel_and_locks_during_a_take"]
    idle = case["idle"]
    assert idle["shown"] is True
    assert idle["heading"] == "Hear the target"
    assert idle["vowels"] == _vowels(pressed="ah", disabled=False)
    assert idle["players"] == 1
    assert (idle["playerShown"], idle["src"], idle["note"]) == (True, "blob:sketch-1", "")
    ee = case["ee"]
    assert ee["vowels"] == _vowels(pressed="ee", disabled=False)
    assert ee["src"] == "blob:sketch-2"
    for phase in ("starting", "running", "finishing"):
        view = case[phase]
        assert view["vowels"] == _vowels(pressed="ee", disabled=True), phase
        assert (view["playerShown"], view["note"]) == (False, "Stop the take first"), phase
    assert case["starting"]["paused"] is True
    recap = case["recap"]
    assert recap["vowels"] == _vowels(pressed="ee", disabled=False)
    assert (recap["playerShown"], recap["src"], recap["note"]) == (True, "blob:sketch-2", "")
    assert case["requests"] == [
        [{"kind": "target", "vowel": "a"}],
        [{"kind": "target", "vowel": "i"}],
    ]
    assert case["released"] == ["blob:sketch-1"]


def test_hear_the_target_asks_before_the_browser_runtime_downloads(flow) -> None:
    """In the browser build, opening Practice without the runtime renders
    nothing and shows no question; a vowel press asks, and agreeing renders
    that vowel. With the runtime installed, opening Practice renders "ah"
    without asking; after Settings removed it, the next vowel press asks
    again instead of downloading. Returning to Practice after installing the
    runtime in Settings renders without a vowel press."""
    case = flow["hear_the_target_asks_before_the_browser_runtime_downloads"]
    opened = case["freshOpened"]
    assert (opened["playerShown"], opened["src"], opened["notice"], opened["requests"]) == (
        False,
        None,
        False,
        0,
    )
    asked = case["freshAsked"]
    assert (asked["notice"], asked["requests"]) == (True, 0)
    agreed = case["freshAgreed"]
    assert agreed["vowels"] == _vowels(pressed="ee", disabled=False)
    assert (agreed["playerShown"], agreed["src"], agreed["notice"], agreed["requests"]) == (
        True,
        "blob:sketch-1",
        False,
        1,
    )
    installed = case["installedOpened"]
    assert (installed["src"], installed["notice"], installed["requests"]) == (
        "blob:sketch-1",
        False,
        1,
    )
    removed = case["afterRemoval"]
    assert (removed["notice"], removed["requests"]) == (True, 1)
    before = case["beforeInstall"]
    assert (before["playerShown"], before["requests"]) == (False, 0)
    returned = case["installedFromSettings"]
    assert (returned["playerShown"], returned["src"], returned["notice"], returned["requests"]) == (
        True,
        "blob:sketch-1",
        False,
        1,
    )


def test_hear_the_target_drops_a_render_that_lands_during_a_take(flow) -> None:
    """A render still pending when Start is pressed never reaches the player:
    its audio is released, and the target is rendered again once the take
    ends."""
    case = flow["hear_the_target_drops_a_render_pending_at_start"]
    assert case["duringTake"] == {"src": None, "released": ["blob:stale"]}
    assert case["requestsAfterTake"] == 2
    assert case["afterTake"] == "blob:fresh"


def test_hear_the_target_reports_a_failed_render_without_retrying_it(flow) -> None:
    """With "ah" loaded and playing, picking "ee" stops and releases the "ah"
    audio before the render replies, so a failed "ee" render leaves nothing
    to play. The failure is reported once and not requested again on its own;
    picking a vowel asks again."""
    case = flow["hear_the_target_reports_a_failed_render_once"]
    assert case["afterFailure"] == {
        "renders": 2,
        "note": "Couldn't render the target sound",
        "playerShown": True,
        "src": None,
        "paused": True,
        "released": ["blob:ah"],
    }
    assert case["rendersAfterPick"] == 3


def test_hear_the_target_is_absent_without_synthesis_and_waits_for_both_bands(flow) -> None:
    """Without the synthesizer the block is absent and nothing is rendered.
    With only a pitch band it is absent too, also during a take. When the
    server reports the renderer missing, the block goes away and stays away
    on the next visit although /config still lists the renderer."""
    case = flow["hear_the_target_without_synthesis_or_a_band"]
    assert case["withoutSynthesis"] == {"shown": False, "requests": 0}
    assert case["missingBand"] == {"shown": False, "requests": 0}
    assert case["missingBandDuringTake"] is False
    assert case["beforeRefusal"] is True
    assert case["afterRefusal"] is False
    assert case["afterRevisit"] == {"shown": False, "requests": 1}
    assert case["refusalWarnings"] == []
