"""Behaviour tests for Practice's running view beyond the gauge (#1084 P4), driven through jsdom.

``tests/web_golden/practice_flow_running_cases.mjs`` boots the real Practice surface; these cases
read the live number over a scripted run of frames on a fake clock, peek in Glance by Space and by
a press and hold, and the reference ramp with its honesty line.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.xdist_group(name="practice_flow")


def test_the_live_number_changes_at_most_every_200_ms_and_only_for_a_2_hz_move(flow) -> None:
    """The feed smooths pitch over 150 ms; the gauge writes a new number only 200 ms after the last
    one and only when it moved 2 Hz or more, so it never changes faster than five times a second."""
    assert flow["readout_number_changes_at_a_readable_rate"]["seen"] == [
        [0, "—"],  # the voicing gate drops the first voiced frame
        [0, "200"],
        [100, "200"],
        [160, "200"],  # the feed reads 230 Hz, but only 160 ms have passed
        [220, "230"],
        [400, "230"],  # 231 Hz, 180 ms after the last change
        [450, "230"],  # 231 Hz is a 1 Hz move
        [700, "236"],  # the feed's median of 231 and 241 Hz
    ]


def test_space_held_in_glance_peeks_and_never_stops_or_restarts_the_take(flow) -> None:
    case = flow["space_peeks_in_glance_while_a_take_runs"]
    assert case["peekText"] == "Hold to peek"
    assert case["held"] is True
    assert case["duringHold"] is True
    assert case["afterRelease"] is False
    assert case["onButton"] is True
    assert case["buttonPeek"] is True
    assert (case["starts"], case["stops"], case["circle"], case["running"]) == (1, 0, "Stop", True)


def test_space_in_guide_while_running_does_nothing_to_the_take(flow) -> None:
    case = flow["space_in_guide_while_running_neither_stops_nor_restarts"]
    assert case == {"prevented": True, "starts": 1, "stops": 0, "circle": "Stop"}


def test_a_press_and_hold_on_the_gauge_or_its_button_peeks_until_released(flow) -> None:
    case = flow["press_and_hold_peeks_in_glance"]
    assert case == {"onButton": True, "released": False, "onGauge": True, "cancelled": False}


def test_the_reference_ramp_and_honesty_line_follow_practices_gender_coding(flow) -> None:
    case = flow["reference_ramp_and_honesty_line_follow_practice_coding"]
    # Band 165-255 Hz draws the domain 75-345 Hz; masculine 90-155, androgynous 145-175 and
    # feminine 165-255 Hz sit on it, low to high.
    assert case["onIdle"]["ramp"] == {
        "shown": True,
        "flagged": True,
        "steps": [
            {"label": "masculine", "top": "70.37%", "height": "24.07%"},
            {"label": "androgynous", "top": "62.96%", "height": "11.11%"},
            {"label": "feminine", "top": "33.33%", "height": "33.33%"},
        ],
    }
    assert case["onIdle"]["note"] == "Reference ranges — an overlay you turned on, not a verdict."
    # Live resonance has no reference underlay, so neither the ramp nor the line shows.
    assert case["resonanceOnly"] == {"ramp": "none", "noteHidden": True}
    # The ramp stays while a take runs; the stylesheet hides its words and the line.
    assert case["running"] == {"steps": 3, "words": ["masculine", "androgynous", "feminine"]}
    assert case["off"] == {
        "ramp": {"shown": False, "flagged": False, "steps": []},
        "noteHidden": True,
    }
