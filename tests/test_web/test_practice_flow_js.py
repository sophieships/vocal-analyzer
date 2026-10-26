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

Siblings: ``test_practice_gauges_js.py`` covers the live gauges and their
picker, ``test_practice_targets_js.py`` the target bands and
``test_practice_hear_target_js.py`` Hear the target;
``test_practice_recap_flow_js.py`` covers the recap Stop opens and
its Save and Discard; ``test_home_practice_dom.py`` renders the recap and live cockpit
from seeded state; ``test_practice_watcher_js.py`` covers the saved-analysis
watcher's reconnect and probe outcomes.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.xdist_group(name="practice_flow")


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
    """A mid-take disconnect recovers the logged audio and links its analysis."""
    case = flow["connection_drop_after_voice_keeps_the_take"]
    recap = case["recap"]
    assert recap["recapShown"] is True
    assert recap["saveShown"] is True
    assert recap["status"] == "Connection lost. The take was kept — save or discard it."
    assert case["submitted"] == [["recovered-job"]]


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
        assert "0%pitch in the target band" in recap["stats"], name
    stats = flow["onset_frame_is_gated_from_the_take"]["stats"]
    assert "Median pitch —" in stats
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
