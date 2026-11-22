"""Behaviour tests for Practice's live gauges, driven through jsdom.

``tests/web_golden/practice_flow.mjs`` boots the real Practice surface; these
cases read what the gauges show (labels, band edges, the resonance unit and
rounding) and what the gauge picker persists. The take
lifecycle is in ``test_practice_flow_js.py``.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.xdist_group(name="practice_flow")


def test_take_settings_show_chooses_the_gauges_and_persists_the_choice(flow) -> None:
    case = flow["gauge_picker_persists_the_choice"]
    assert case["initial"] == ["Live pitch"]
    assert case["initialChip"] == ["Pitch"]
    assert case["resonance"]["gauges"] == ["Live resonance (F1\u2013F3)"]
    assert case["resonance"]["chip"] == ["Resonance"]
    assert case["both"] == ["Live pitch", "Live resonance (F1\u2013F3)"]
    assert case["bothSplit"] is True
    # The band line states the pitch band, so it shows while a pitch gauge does.
    assert case["initialTargetLine"] is True
    assert case["resonance"]["targetLine"] is False
    assert case["bothTargetLine"] is True
    rings = [
        [b for b in patch["layout"]["practice"] if b["type"] == "ring"] for patch in case["patches"]
    ]
    assert [ring[0]["fields"] for ring in rings] == [
        ["formant_dispersion"],
        ["f0", "formant_dispersion"],
    ]


def test_a_gauge_click_before_preferences_load_still_lands_and_persists(flow) -> None:
    case = flow["gauge_click_before_preferences_load"]
    assert case["beforeLoad"] == ["Live resonance (F1\u2013F3)"]
    assert len(case["patches"]) == 1
    assert case["afterLoad"] == ["Live resonance (F1\u2013F3)"]


def test_gauges_label_their_band_edges_and_round_resonance(flow) -> None:
    """The pitch gauge shows its band edges from the loaded targets; the live
    resonance numeral rounds to 10 Hz."""
    case = flow["resonance_readouts"]
    pitch, _ = case["idle"]
    assert (pitch["lo"], pitch["hi"], pitch["edgesHidden"]) == ("165", "255", False)
    live_pitch, live_resonance = case["liveHz"]
    assert live_pitch["numeral"] == "200"
    assert (live_resonance["numeral"], live_resonance["unit"]) == ("1230", "Hz")
    assert live_resonance["spoken"].startswith("Live resonance (F1\u2013F3) 1230 Hz")


def test_live_resonance_is_never_judged_against_the_offline_band(flow) -> None:
    """A resonance band is targeted (1175-1300 Hz) and the settled live value
    (1230 Hz) sits inside it, yet the resonance gauge draws no zone or edge
    numerals and gives no in/near/out verdict, on screen or spoken, while the
    pitch gauge keeps its band and verdict. The page says once why, in the
    gauge's note, so the resonance pill stays empty."""
    case = flow["resonance_readouts"]
    idle_pitch, idle_resonance = case["idle"]
    live_pitch, live_resonance = case["liveHz"]
    assert idle_pitch["zoneShown"] is True
    for gauge in (idle_resonance, live_resonance):
        assert gauge["zoneShown"] is False
        assert gauge["edgesHidden"] is True
    no_band = "Live resonance is a rougher estimate, so it has no band."
    assert (live_resonance["pill"], live_resonance["status"]) == ("", "none")
    assert live_resonance["spoken"] == "Live resonance (F1\u2013F3) 1230 Hz, " + no_band
    assert (live_pitch["pill"], live_pitch["status"]) == ("inside your band", "in")
    assert live_pitch["spoken"] == "Live pitch 200 Hz, inside your band"
    assert case["noBandMentions"] == 1


def test_the_resonance_display_unit_switches_live_to_vtl_cm(flow) -> None:
    """Flipping display.resonance_unit re-renders the numeral, unit, spoken
    readout in derived VTL cm (17500 / Hz, one decimal), without
    rebuilding the gauges."""
    case = flow["resonance_readouts"]
    _, resonance = case["liveCm"]
    assert (resonance["numeral"], resonance["unit"]) == ("14.2", "cm")
    assert resonance["spoken"].startswith("Live resonance (F1\u2013F3) 14.2 cm")


def test_silent_frames_add_nothing_to_live_resonance(flow) -> None:
    """Silent packets still carrying a 1600 Hz resonance value, and the onset
    frame after them, leave the 1000 Hz estimate alone: the trace has a gap
    for every one of them, the readout stays 1000 Hz and the saved take's
    median is 1000 Hz."""
    case = flow["silent_frames_add_nothing_to_resonance"]
    assert case["voicedTrace"] == [None, 1000, 1000, 1000, 1000, 1000]
    assert case["afterSilence"] == [None] * 11
    assert case["afterSilenceGauge"] == "1000"
    assert case["resumed"] == 1000
    assert case["savedMedian"] == 1000


def test_silence_leaves_the_resonance_median_where_the_voice_left_it(flow) -> None:
    """Seven voiced 20 ms frames (four at 1200 Hz, three at 800 Hz) read 1200 Hz.
    Every reading painted in the next 300 ms is that reading, unfaded. Every
    reading painted over the following 2.9 s of silence is 1200 Hz, first
    unfaded and then faded once the voice has been gone 600 ms; an estimate aged
    by the clock would drop the 1200 Hz frames and read 800 Hz "Stabilizing…".
    When the voice returns, the eight frames (five at 1200 Hz) give a steady
    1200 Hz reading."""
    case = flow["silence_leaves_the_resonance_median_where_the_voice_left_it"]
    steady = {"numeral": "1200", "pill": "", "voiced": "true"}
    faded = {"numeral": "1200", "pill": "", "voiced": "false"}
    assert case["voicedReading"] == steady
    assert case["shortGap"] == [steady]
    assert case["longSilence"] == [steady, faded]
    assert case["resumed"] == steady


def test_the_gauges_show_a_placeholder_at_rest_wait_armed_and_go_live_with_a_number(flow) -> None:
    """At rest each gauge names its metric beside Explain and shows three dashes; pitch carries the
    band line with Edit and the caption, resonance says it has no band (a phone line too). Start
    arms both with nothing in the number or the pill; the first voiced frames make them live."""
    case = flow["gauges_move_from_idle_to_armed_to_live"]
    band = "Your band165\u2013255 HzEdit"
    pitch_notes = [["idle armed", band], ["idle", "Your pitch shows here as you speak."]]
    resonance_notes = [
        ["idle", "Live estimate, so it has no band."],
        ["idle", "live estimate, no band"],
        ["armed live", "Live resonance is a rougher estimate, so it has no band."],
    ]
    pitch, resonance = case["idle"]
    assert pitch == {
        "phase": "idle",
        "name": "Pitch",
        "explain": "Explain pitch",
        "placeholder": "\u2013 \u2013 \u2013",
        "number": "",
        "pill": "",
        "notes": pitch_notes,
    }
    assert resonance == {
        "phase": "idle",
        "name": "Live resonance (F1\u2013F3)",
        "explain": "Explain resonance",
        "placeholder": "\u2013 \u2013 \u2013",
        "number": "",
        "pill": "",
        "notes": resonance_notes,
    }
    assert case["editLink"] == ["Edit", "#settings", "Edit your pitch band"]
    assert [(g["phase"], g["number"], g["pill"]) for g in case["armed"]] == [
        ("armed", "", ""),
        ("armed", "", ""),
    ]
    live_pitch, live_resonance = case["live"]
    assert (live_pitch["phase"], live_pitch["number"], live_pitch["pill"]) == (
        "live",
        "200",
        "inside your band",
    )
    # Five frames in, the estimate is still settling: resonance's pill says only that, and the
    # note says why there is no band.
    assert (live_resonance["phase"], live_resonance["number"], live_resonance["pill"]) == (
        "live",
        "1230",
        "Stabilizing\u2026",
    )
