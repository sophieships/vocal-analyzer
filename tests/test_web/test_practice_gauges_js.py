"""Behaviour tests for Practice's live gauges, driven through jsdom.

``tests/web_golden/practice_flow.mjs`` boots the real Practice surface; these
cases read what the gauges show (labels, band edges, the resonance unit and
rounding) and what the gauge picker persists. The take
lifecycle is in ``test_practice_flow_js.py``.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.xdist_group(name="practice_flow")


def test_the_metric_chip_chooses_the_gauges_and_persists_the_choice(flow) -> None:
    case = flow["gauge_picker_persists_the_choice"]
    assert case["initial"] == ["Live pitch"]
    assert case["initialChip"] == "Live gauges: Pitch"
    assert case["resonance"]["gauges"] == ["Live resonance · dispersion"]
    assert case["resonance"]["chip"] == "Live gauges: Resonance"
    assert case["resonance"]["sheetOpen"] is False
    assert case["both"] == ["Live pitch", "Live resonance · dispersion"]
    assert case["bothSplit"] is True
    # The target line states the pitch band, so it shows while a pitch gauge does.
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
    assert case["beforeLoad"] == ["Live resonance · dispersion"]
    assert len(case["patches"]) == 1
    assert case["afterLoad"] == ["Live resonance · dispersion"]


def test_gauges_label_their_band_edges_and_round_resonance(flow) -> None:
    """The pitch gauge shows its band edges from the loaded targets; the live
    resonance numeral rounds to 10 Hz."""
    case = flow["resonance_readouts"]
    pitch, _ = case["idle"]
    assert (pitch["lo"], pitch["hi"], pitch["edgesHidden"]) == ("165 Hz", "255 Hz", False)
    live_pitch, live_resonance = case["liveHz"]
    assert live_pitch["numeral"] == "200"
    assert (live_resonance["numeral"], live_resonance["unit"]) == ("1230", "Hz")
    assert live_resonance["spoken"].startswith("Live resonance · dispersion 1230 Hz")


def test_live_resonance_is_never_judged_against_the_offline_band(flow) -> None:
    """A resonance band is targeted (1175-1300 Hz) and the settled live value
    (1230 Hz) sits inside it, yet the resonance gauge draws no zone or edge
    numerals and gives no in/near/out verdict, on screen or spoken, while the
    pitch gauge keeps its band and verdict. The page says once why."""
    case = flow["resonance_readouts"]
    idle_pitch, idle_resonance = case["idle"]
    live_pitch, live_resonance = case["liveHz"]
    assert idle_pitch["zoneShown"] is True
    for gauge in (idle_resonance, live_resonance):
        assert gauge["zoneShown"] is False
        assert gauge["edgesHidden"] is True
    no_band = "Live resonance is a rougher estimate, so it has no band."
    assert (live_resonance["pill"], live_resonance["status"]) == (no_band, "none")
    assert live_resonance["spoken"] == "Live resonance · dispersion 1230 Hz, " + no_band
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
    assert resonance["spoken"].startswith("Live resonance · dispersion 14.2 cm")


def test_silent_frames_add_nothing_to_live_resonance(flow) -> None:
    """Silent packets still carrying a 1600 Hz resonance value, and the onset
    frame after them, leave the 1000 Hz estimate alone: the trace has a gap
    for every one of them, the readout stays 1000 Hz and the recap's median
    is 1000 Hz."""
    case = flow["silent_frames_add_nothing_to_resonance"]
    assert case["voicedTrace"] == [None, 1000, 1000, 1000, 1000, 1000]
    assert case["afterSilence"] == [None] * 11
    assert case["afterSilenceGauge"] == "1000"
    assert case["resumed"] == 1000
    assert "Resonance 1000 Hz live estimate, no band" in case["recap"]
