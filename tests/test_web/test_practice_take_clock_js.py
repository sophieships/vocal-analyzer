"""Behaviour tests for the Transport's clock during a Practice take, driven through jsdom.

The cases live in ``tests/web_golden/practice_flow_take_figures_cases.mjs`` and
run with the rest of ``practice_flow.mjs`` through the ``flow`` fixture: when
the clock starts, which feedback mode counts the time inside the band, and what
silence mid-take leaves on the gauge.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.xdist_group(name="practice_flow")


def test_the_clock_starts_at_the_first_voiced_frame_and_resets_for_a_new_take(flow) -> None:
    """Before any voice the transport reads "Ready when you are". The onset gate drops the first
    of three voiced 200 Hz frames, so the clock starts at the second; 5 s later
    it reads 0:05, and Guide counts the two scored seconds inside 165-255 Hz.
    The next take waits for its voice again, with an empty trace."""
    case = flow["new_take_starts_every_counter_fresh"]
    assert case["beforeVoice"]["transportTime"] is None
    assert case["beforeVoice"]["transportTitle"] == "Ready when you are"
    assert case["running"]["transportTime"] == "0:05"
    assert case["running"]["inBand"] == "0:02 inside your band"
    assert case["runningTrace"], "the take drew a trace"
    assert case["newTake"]["transportTime"] is None
    assert case["newTake"]["transportTitle"] == "Ready when you are"
    assert case["newTakeTrace"] == ""
    assert case["newTake"]["gaugesShown"] is True


def test_only_guide_counts_the_time_inside_the_band(flow) -> None:
    """Each mode scores the same two in-band seconds; only Guide shows them."""
    case = flow["time_in_band_shows_only_in_guide"]
    assert case["guide"]["inBand"] == "0:02 inside your band"
    # Audio that arrives ahead of the clock never reads more time in the band than the clock.
    assert case["guide"]["beforeTheClock"] == "0:00 inside your band"
    assert case["glance"]["inBand"] is None
    assert case["blind"]["inBand"] is None
    for mode, label in (("guide", "Guide"), ("glance", "Glance"), ("blind", "Blind")):
        assert case[mode]["fb"] == mode
        assert case[mode]["time"] == "0:03"
        assert case[mode]["dwell"] == 2
        assert case[mode]["chip"] == "Feedback: " + label
    assert case["glance"]["caption"] == "Trust your ear. The gauge is here when you want it."
    assert case["blind"]["listenFor"] == "Where the sound sits, and whether it feels easy"


def test_silence_mid_take_dims_the_last_number_and_never_shows_zero(flow) -> None:
    case = flow["silence_mid_take_dims_the_number_and_keeps_the_clock"]
    assert case["voicedNumber"] == "200"
    assert case["silentNumber"] == "200"
    assert case["voiced"] == "false"
    assert case["time"] == "0:02"
