"""Behaviour tests for the saved take's card in Practice, through jsdom.

``tests/web_golden/practice_saved_card.mjs`` boots the real Practice surface, saves a take,
reports its analysis done and answers the application's read of the take's session: the card's
resonance in each unit and for each unavailable reason, one read for a repeated done, a newer
Save dropping an older result, the read failure with Retry, Start and its preflight, Dismiss
before done, a change of unit in Settings, and an analysis running at boot. The notice's steps
before done are in ``test_practice_saved_notice_js.py``; generated event sequences against the
Save's machine are in ``practice-saved-take-machine.test.ts``.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.test_web.practice_flow_harness import run_harness

pytestmark = pytest.mark.xdist_group(name="practice_saved_card")

READY = "finished | The full reading is ready | "
ANALYZING = "progress | Analyzing your take | Waiting for the analyzer, step 1 of 4"
ACTIONS = ["Open in Recordings", "Dismiss"]
LABEL = "Resonance (F1\u2013F3)"
# The faint dashes in place of a value.
DASHES = "\u2013 \u2013 \u2013"


@pytest.fixture(scope="module")
def cards() -> dict[str, Any]:
    """Run every harness case once and return {case: observations}."""
    return run_harness("practice_saved_card.mjs")


def _resonance(value: str, caption: str, faint: bool) -> dict[str, Any]:
    return {"label": LABEL, "value": value, "caption": caption, "faint": faint}


def test_the_card_shows_the_takes_resonance_in_the_settings_unit(cards) -> None:
    """1183.4 Hz rounds to 1180 Hz; 1190 Hz is 35000 / 2380 = 14.7 cm. The support reads as
    m:ss from a minute up and in seconds under it."""
    case = cards["card_resonance"]
    for name in ("hz", "hz_under_a_minute", "cm"):
        assert case[name]["summary"] == READY
        assert case[name]["actions"] == ACTIONS
        assert case[name]["failed"] is None
        assert case[name]["reads"] == [["job-7"]]
    assert case["hz"]["resonance"] == _resonance(
        "1180 Hz", "The middle value over 2:21 of your voice.", False
    )
    assert case["hz_under_a_minute"]["resonance"] == _resonance(
        "1180 Hz", "The middle value over 42 s of your voice.", False
    )
    assert case["cm"]["resonance"] == _resonance(
        "14.7 cm", "The middle value over 2:21 of your voice.", False
    )


def test_each_unavailable_reason_has_its_caption(cards) -> None:
    """Without a value the card shows faint dashes and the unit, and says why."""
    case = cards["card_resonance"]
    short = "Too little voice to measure: under half a second."
    assert case["short_support"]["resonance"] == _resonance(DASHES + " Hz", short, True)
    assert case["short_support_cm"]["resonance"] == _resonance(DASHES + " cm", short, True)
    for name in ("no_tracks", "malformed_tracks"):
        assert case[name]["resonance"] == _resonance(
            DASHES + " Hz", "Not measured for this take.", True
        )


def test_a_report_without_the_f1_f3_field_reads_not_measured(cards) -> None:
    missing = cards["card_resonance"]["missing"]
    assert missing["summary"] == READY
    assert missing["resonance"] == _resonance(DASHES + " Hz", "Not measured for this take.", True)


def test_a_repeated_done_reads_once_and_shows_one_card(cards) -> None:
    """The progress notice stays while the result is read; a second done neither reads again
    nor puts a new card on the page."""
    case = cards["repeated_done"]
    assert case["whileReading"] == ANALYZING
    assert case["reads"] == [["job-7"]]
    assert case["notices"] == 1
    assert case["sameNode"] is True
    assert case["insertedAfter"] == []
    assert case["card"]["resonance"]["value"] == "1180 Hz"


def test_a_newer_save_drops_the_older_takes_result(cards) -> None:
    """Take 1's result (1500 Hz) arrives after take 2's Save: take 2's progress notice stays,
    and take 2's own result fills its card."""
    case = cards["newer_save_drops_older"]
    assert case["afterOlder"]["summary"] == ANALYZING
    assert case["afterOlder"]["resonance"] is None
    assert case["afterNewer"]["resonance"] == _resonance(
        "1180 Hz", "The middle value over 42 s of your voice.", False
    )
    assert case["reads"] == [["job-1"], ["job-2"]]


def test_a_failed_read_offers_retry_which_fills_the_card_in_place(cards) -> None:
    case = cards["read_failure_retry"]
    assert case["failed"] == {
        "summary": READY,
        "actions": ACTIONS,
        "resonance": None,
        "failed": {"text": "Couldn't load the take's resonance.", "buttons": ["Retry"]},
    }
    assert case["retryDisabled"] is True
    assert case["retryFocused"] is True
    assert case["filled"]["resonance"] == _resonance(
        "1180 Hz", "The middle value over 2:21 of your voice.", False
    )
    assert case["filled"]["failed"] is None
    assert case["sameNode"] is True
    assert case["focusedAction"] == "Open in Recordings"
    assert case["reads"] == 2


def test_start_removes_the_card_and_a_running_take_gets_none(cards) -> None:
    case = cards["start_and_running_take"]
    assert case["before"] == READY
    assert case["afterStart"] is None
    assert case["duringTake"] == {"card": None, "reads": 0}
    assert case["readAfterStart"] is None


def test_pressing_start_removes_the_card_and_the_microphone_prompt_adds_none(cards) -> None:
    """Start is held at the browser's microphone prompt: the card or progress notice leaves at the
    press for the prompt's notice, and a done (no read) or a read resolving meanwhile puts no card
    up."""
    case = cards["start_preflight"]
    assert case["card"]["before"] == READY
    assert case["done"]["before"] == ANALYZING
    assert case["read"]["before"] == ANALYZING
    for timing in ("card", "done", "read"):
        assert case[timing]["afterPress"] == {
            "take": "closed",
            "notice": "progress | Waiting for your browser",
        }
        assert case[timing]["duringPrompt"] == "progress | Waiting for your browser"
    assert case["done"]["reads"] == 0


def test_a_start_replaced_by_a_newer_one_while_the_prompt_is_open_starts_one_take(cards) -> None:
    """Start pressed twice while the browser's microphone prompt is open starts no take until the
    person allows the microphone, then one take, the newer press's, with the saved take's card
    gone."""
    case = cards["superseded_start"]
    assert case["before"] == READY
    assert case["waiting"] == {"take": "closed", "newClients": 0}
    assert case["allowed"] == {"take": "starting", "newClients": 1, "card": None}


def test_dismiss_before_done_reads_nothing(cards) -> None:
    """Dismissed before its analysis finishes, the take gets no read in Practice; Recordings
    still refreshes to list it."""
    case = cards["dismiss_before_done"]
    assert case == {"notice": None, "reads": [], "refreshes": 1}


def test_the_card_follows_a_change_of_unit_in_settings(cards) -> None:
    """1183.4 Hz reads 1180 Hz; after Settings picks cm it reads 35000 / 2366.8 = 14.8 cm,
    without reading the take again."""
    case = cards["settings_unit_change"]
    assert case["before"] == "1180 Hz"
    assert case["saved"] == "vtl_cm"
    assert case["after"] == _resonance(
        "14.8 cm", "The middle value over 2:21 of your voice.", False
    )
    assert case["reads"] == 1


def test_an_analysis_running_at_boot_shows_no_card(cards) -> None:
    """listActiveJobs returns a running analysis at boot; Recordings follows it to done, and
    Practice reads nothing for it, alone and after a later Save whose notice stays."""
    case = cards["restored_analysis"]
    for name in ("alone", "with_save"):
        assert case[name]["whileRunning"] is None
        assert case[name]["followed"] is True
        assert case[name]["finished"] is True
        assert case[name]["reads"] == []
    assert case["alone"]["afterDone"] is None
    assert case["with_save"]["afterDone"] == ANALYZING
