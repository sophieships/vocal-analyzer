import sys

import pytest

from vocal_analyzer.synthesis import (
    SketchUnavailable,
    SynthesisUnavailable,
    render_sketch,
    sketch_from_targets,
)
from vocal_analyzer.synthesis.sketch import HILLENBRAND


def test_target_midpoints_and_tube_frame():
    params = sketch_from_targets({"low": 100, "high": 400}, {"low": 900, "high": 1100},
                                 vowel=None, duration_s=1.5)
    assert params.f0_hz == 200
    assert params.formants_hz == (500, 1500, 2500, 3500, 4500)


@pytest.mark.parametrize("pitch,resonance", [(None, {"low": 900, "high": 1100}),
                                             ({"low": 100, "high": 200}, None)])
def test_missing_band_is_unavailable(pitch, resonance):
    with pytest.raises(SketchUnavailable, match="target bands"):
        sketch_from_targets(pitch, resonance, vowel="a", duration_s=1.5)


def test_hillenbrand_matches_pinned_instrument():
    instrument = pytest.importorskip("klattwerk")
    for voice, vowels in HILLENBRAND.items():
        for vowel, formants in vowels.items():
            assert formants == instrument.VOWELS[voice][vowel]


def test_renderer_unavailable(monkeypatch):
    params = sketch_from_targets({"low": 100, "high": 200}, {"low": 900, "high": 1100},
                                 vowel="a", duration_s=1.5)
    monkeypatch.setitem(sys.modules, "klattwerk", None)
    with pytest.raises(SynthesisUnavailable, match="make sync"):
        render_sketch(params)

