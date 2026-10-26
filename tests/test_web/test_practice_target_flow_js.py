"""Practice takes scored against the served pitch band: the goal dwell counts
frames inside the raw inclusive band, with no near margin widening it; a
pitch exercise's tolerance shapes the live verdict without adding dwell; and
a tracking-only profile scores nothing. The cases live in
``tests/web_golden/practice_flow_target_cases.mjs`` and run with the rest of
``practice_flow.mjs`` through the ``flow`` fixture."""

from __future__ import annotations


def test_live_pitch_uses_exercise_tolerance_without_extending_dwell(flow) -> None:
    assert flow["live_pitch_uses_exercise_tolerance"] == [
        {"pill": "near your band, 4 Hz under", "status": "near", "dwell": 0},
        {"pill": "near your band, 4 Hz under", "status": "near", "dwell": 0},
        {"pill": "4 Hz under your band", "status": "out", "dwell": 0},
        {"pill": "at the edge of your band", "status": "near", "dwell": 0},
        {"pill": "at the edge of your band", "status": "in", "dwell": 1},
        {"pill": "at the edge of your band", "status": "in", "dwell": 1},
        {"pill": "at the edge of your band", "status": "in", "dwell": 1},
        {"pill": "at the edge of your band", "status": "near", "dwell": 0},
    ]


def test_goal_dwell_uses_raw_inclusive_band_for_one_second_of_frames(flow) -> None:
    inside, below, low, high = flow["goal_dwell_uses_raw_band"]
    assert inside == {"dwell": 1, "scored": 1, "cells": ["0:01", "100%"]}
    assert below == {"dwell": 0, "scored": 1, "cells": ["0:00", "0%"]}
    assert low == {"dwell": 1, "scored": 1, "cells": ["0:01", "100%"]}
    assert high == {"dwell": 1, "scored": 1, "cells": ["0:01", "100%"]}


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
