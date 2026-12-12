"""Behavior tests for Practice's target bands, driven through jsdom.

``tests/web_golden/practice_flow.mjs`` boots the real Practice surface; these
cases cover goal saves made in Settings, target loading and refresh failures, the bands a take
keeps, and band provenance. The take lifecycle is in ``test_practice_flow_js.py``.
"""

from __future__ import annotations

import json

import pytest

from tests.helpers.exercises import exercises_by_id
from tests.test_web.surface_harness import REPO_ROOT

pytestmark = pytest.mark.xdist_group(name="practice_flow")


def test_a_goal_saved_in_settings_shows_that_goals_cues_on_return_to_practice(flow) -> None:
    """Saving a different base profile in Settings and returning to Practice in
    the same page refetches the exercise list, so the cue and the plan follow
    the saved goal without a reload."""
    assert flow["a_goal_saved_in_settings_brings_its_cues"] == {
        "before": {
            "cue": "Keep it bright.",
            "plan": "Higher pitch: A starter session that works on raising pitch toward your "
            "band. It changes as you save takes.",
        },
        "after": {
            "cue": "Let it go warm and dark.",
            "plan": "Lower pitch: A starter session that works on lowering pitch toward your "
            "band. It changes as you save takes.",
        },
        "requests": 2,
    }


def test_a_goal_saved_in_settings_waits_for_the_take_and_its_recap(flow) -> None:
    """A take still finishing when Practice is shown again keeps the old
    goal's list and the picked exercise, and so does its recap, which names
    the exercise the take practiced. Once the recap is discarded the list for
    the saved goal replaces it and the picked exercise shows its new cue."""
    assert flow["a_goal_saved_in_settings_waits_for_the_take"] == {
        "finishing": {"cue": "Keep it bright.", "exercise": "resonance-target", "requests": 1},
        "ended": {"cue": "Keep it bright.", "requests": 1},
        "recapExercise": "Resonance target",
        "discarded": {"cue": "Let it go warm and dark.", "requests": 2},
    }


@pytest.mark.live_python
def test_practice_and_home_paint_the_profile_targets_without_the_runtime(flow) -> None:
    """Practice loads the complete exercise library without the analysis runtime."""
    case = flow["targets_paint_without_the_runtime"]
    catalog = json.loads((REPO_ROOT / "web/app/application/catalog.json").read_text())
    goal = "feminine_reference"
    bands = next(p for p in catalog["profiles"]["profiles"] if p["key"] == goal)["target_bands"]

    pitch = bands["pitch"]
    assert case["practice"]["targetText"] == f"{pitch['low']}\u2013{pitch['high']} Hz"
    assert sorted(case["practice"]["exercises"]) == sorted(exercises_by_id())
    assert case["runtimeCalls"] == []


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
        "Couldn't refresh your band. This take is scored against the last one loaded."
    )
    assert any("Practice target load failed" in w for w in case["warnings"])


def test_a_failed_first_target_load_runs_the_take_unscored_and_says_why(flow) -> None:
    case = flow["target_first_load_failure"]
    assert case["after"]["targetText"] == "Couldn't load"
    assert case["after"]["status"] == (
        "Couldn't load your band, so this take's pitch isn't scored against one."
    )
    assert case["gauge"]["edgesHidden"] is True
    assert ("Your band couldn't be loaded, so this take wasn't scored against it.") in case[
        "recap"
    ]["stats"]
    assert case["record"] == {"target_low": None, "target_high": None, "percent_in_target": None}


def test_a_take_keeps_the_bands_it_started_with_until_it_resolves(flow) -> None:
    """A targets refresh that resolves mid-take moves the profile band to
    300-400 Hz. The take keeps scoring and showing 165-255 through the recap;
    Discard hands the aside back to the refreshed band. A startup that fails
    before a recap also hands it back. Of the five 1 s frames sung, the voicing
    gate drops the first, so the take has 0:04 of voiced time."""
    case = flow["take_keeps_its_bands_until_resolved"]
    assert case["midTake"]["targetText"] == "165\u2013255 Hz"
    assert case["recap"]["targetText"] == "165\u2013255 Hz"
    caption = "The median of the take, measured against your band, 165\u2013255 Hz."
    assert caption in case["recap"]["stats"]
    assert "Time in your band 100% of 0:04 voiced time" in case["recap"]["stats"]
    assert case["afterDiscard"]["targetText"] == "300\u2013400 Hz"

    failed = flow["failed_startup_thaws_the_bands"]
    assert failed == {"midTake": "165\u2013255 Hz", "afterReset": "300\u2013400 Hz"}


def test_the_target_line_says_when_the_band_is_custom(flow) -> None:
    case = flow["target_line_follows_overrides"]
    assert case["profile"] == {"label": "Your band", "value": "165\u2013255 Hz"}
    # The fake server keeps serving the profile's band; the line names the override's source.
    assert case["custom"] == {"label": "Your custom band", "value": "165\u2013255 Hz"}
    assert case["editLinks"] == [["Edit", "#settings", "Edit your pitch band"]]
