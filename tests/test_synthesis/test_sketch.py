import json
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.synthesis import (
    SketchUnavailable,
    SynthesisUnavailable,
    match_tilt,
    render_sketch,
    sketch_from_result,
    sketch_from_targets,
)
from vocal_analyzer.synthesis.sketch import HILLENBRAND, _oq


@pytest.fixture
def result():
    fixture = Path(__file__).parents[1] / "fixtures/web/speech_report.json"
    return AnalysisResult.from_dict(json.loads(fixture.read_text())["analysis"])


@pytest.mark.parametrize(
    "mapping, inputs, expected",
    [(_oq, [-100, -10, 0, 5, 10, 100], [0.4, 0.4, 0.6, 0.7, 0.8, 0.8])],
)
def test_source_maps_are_monotone_and_clamped(mapping, inputs, expected):
    values = [mapping(value) for value in inputs]
    assert values == pytest.approx(expected)
    assert values == sorted(values)


def test_absent_metric_provenance(result):
    whole = replace(result.formants.whole_recording, f4_median=None)
    result = replace(result, voice_quality=None,
                     formants=replace(result.formants, whole_recording=whole))
    params = sketch_from_result(result)
    assert params.oq == 0.6
    assert params.tilt_db == params.ah_db == 0
    assert params.formants_hz[3:] == pytest.approx((4166.05, 5356.35), abs=0.5)
    assert "F4 absent: filled from tube frame" in params.provenance
    assert "OQ default 0.6: H1-H2 unavailable" in params.provenance
    assert "Tilt default 0 dB: spectral slope unavailable" in params.provenance
    assert "Aspiration default 0 dB: breathiness unavailable" in params.provenance


def test_measured_sketch_uses_whole_recording_fixture(result):
    params = sketch_from_result(result)
    assert params.f0_hz == 188.8
    assert params.formants_hz == pytest.approx((597.4, 1715.2, 2978.1, 4064.9, 5249.25))
    assert params.oq == pytest.approx(0.7676)
    assert params.tilt_db == 0
    assert params.measured_slope_db_per_oct == -8.35
    assert params.ah_db == 0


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


@pytest.mark.parametrize("vowel", ["a", "i", "u"])
def test_match_tilt(vowel, tmp_path):
    pytest.importorskip("klattwerk")
    import parselmouth

    from vocal_analyzer.engine.voice_quality_perturbation import extract_ltas_measures

    params = sketch_from_targets({"low": 110, "high": 110}, {"low": 1050, "high": 1050},
                                 vowel=vowel, duration_s=1.5)
    wav = tmp_path / "tilted.wav"
    wav.write_bytes(render_sketch(replace(params, tilt_db=12)))
    slope = extract_ltas_measures(parselmouth.Sound(str(wav))).spectral_slope_db_per_oct
    measured = replace(params, tilt_db=0.0, measured_slope_db_per_oct=slope)
    assert match_tilt(measured).tilt_db == pytest.approx(12, abs=4)
