"""Behaviour tests for Practice's Hear the target control, driven through jsdom.

``tests/web_golden/practice_flow.mjs`` boots the real Practice surface; these
cases cover the vowel render, its lock during a take, the runtime download
question, failed and late renders, and when the control is absent. The take
lifecycle is in ``test_practice_flow_js.py``.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.xdist_group(name="practice_flow")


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
