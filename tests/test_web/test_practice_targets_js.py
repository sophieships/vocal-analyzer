"""Behaviour tests for Practice's target bands, driven through jsdom.

``tests/web_golden/practice_flow.mjs`` boots the real Practice surface; these
cases cover goal saves made in Settings, target loading and refresh failures, the bands a take
keeps, and band provenance. The take lifecycle is in ``test_practice_flow_js.py``.
"""

from __future__ import annotations

import json

import pytest

from tests.test_web.home_practice_harness import REPO_ROOT

pytestmark = pytest.mark.xdist_group(name="practice_flow")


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


def test_practice_and_home_paint_the_profile_targets_without_the_runtime(flow) -> None:
    """With the feminine reference saved in the browser store, Practice and
    Home paint its targets without touching the analysis runtime."""
    case = flow["targets_paint_without_the_runtime"]
    catalog = json.loads((REPO_ROOT / "web/app/application/catalog.json").read_text())
    goal = "feminine_reference"
    bands = next(p for p in catalog["profiles"]["profiles"] if p["key"] == goal)["target_bands"]

    pitch = bands["pitch"]
    assert case["practice"]["targetText"] == f"{pitch['low']}\u2013{pitch['high']} Hz"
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
    assert (holding["mainShown"], holding["transportShown"]) == (False, False)
    assert holding["targetText"] == "—"
    revealed = case["revealed"]
    assert (revealed["loaderShown"], revealed["mainShown"], revealed["transportShown"]) == (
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


def test_a_take_keeps_the_bands_it_started_with_until_it_resolves(flow) -> None:
    """A targets refresh that resolves mid-take moves the profile band to
    300-400 Hz. The take keeps scoring and showing 165-255 through the recap;
    Discard hands the aside back to the refreshed band. A startup that fails
    before a recap also hands it back."""
    case = flow["take_keeps_its_bands_until_resolved"]
    assert case["midTake"]["targetText"] == "165\u2013255 Hz"
    assert case["recap"]["targetText"] == "165\u2013255 Hz"
    assert "Time in your band 100 % of voiced time" in case["recap"]["stats"]
    assert case["afterDiscard"]["targetText"] == "300\u2013400 Hz"

    failed = flow["failed_startup_thaws_the_bands"]
    assert failed == {"midTake": "165\u2013255 Hz", "afterReset": "300\u2013400 Hz"}


def test_the_target_line_names_the_profile_only_with_gender_coding_on(flow) -> None:
    case = flow["target_line_follows_coding_and_overrides"]
    assert case["codingOn"] == {
        "label": "Pitch, your band",
        "value": "165\u2013255 Hz",
        "source": "from your feminine reference profile",
    }
    assert case["codingOff"] == {
        "label": "Pitch, your band",
        "value": "165\u2013255 Hz",
        "source": "",
    }
    # The fake server keeps serving the profile's band; the line names the override's source.
    custom = {"label": "Pitch, your band", "value": "165\u2013255 Hz", "source": "Your custom band"}
    assert case["customOff"] == custom
    assert case["customOn"] == custom
    assert case["editLinks"] == [["Edit", "#settings"]]
