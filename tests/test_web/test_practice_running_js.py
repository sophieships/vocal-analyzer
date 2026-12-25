"""Behavior tests for Practice's running view beyond the gauge, driven through jsdom.

``tests/web_golden/practice_flow_running_cases.mjs`` boots the real Practice surface; these cases
read the live number over a scripted run of frames on a fake clock and peek in Glance by Space and
by a press and hold. One case runs the real realtime client (``practice_live_client.mjs``) to end a
take whose take log outlasts the finalization limit.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.xdist_group(name="practice_flow")


def test_the_live_number_changes_at_most_every_200_ms_and_only_for_a_2_hz_move(flow) -> None:
    """The feed smooths pitch over 150 ms; the gauge writes a new number only 200 ms after the last
    one and only when it moved 2 Hz or more, so it never changes faster than five times a second."""
    assert flow["readout_number_changes_at_a_readable_rate"]["seen"] == [
        [0, ""],  # the voicing gate drops the first voiced frame
        [0, "200"],
        [100, "200"],
        [160, "200"],  # the feed reads 230 Hz, but only 160 ms have passed
        [220, "230"],
        [400, "230"],  # 231 Hz, 180 ms after the last change
        [450, "230"],  # 231 Hz is a 1 Hz move
        [700, "236"],  # the feed's median of 231 and 241 Hz
    ]


def test_a_take_started_and_stopped_by_key_from_the_page_keeps_focus_on_its_controls(flow) -> None:
    case = flow["space_and_escape_from_the_page_keep_focus_on_the_take"]
    assert case == {
        "running": "Stop",
        "recap": "Save and analyze",
        "heldSpacePresses": False,
    }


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


def test_a_take_log_flush_outlasting_the_finalization_limit_ends_the_take_once(flow) -> None:
    """Through the real realtime client: the take saved as held job-1 while its take log was still
    flushing at 120 s. One end, one recap with no error over it, and Save submits job-1."""
    case = flow["take_log_flush_outlasting_the_limit_ends_the_take_once"]
    assert case == {
        "ends": 1,
        "status": "Not saved yet.",
        "recap": True,
        "stops": 1,
        "submitted": [["job-1"]],
    }
