from dataclasses import replace
from itertools import product

import pytest

from vocal_analyzer.benchmark_reader.tolerances import comparison_tolerances
from vocal_analyzer.engine.analyzer import AnalysisConfig, analyze_file
from vocal_analyzer.synthesis import render_sketch, sketch_from_targets

_IDENTIFICATION_LIMIT = pytest.mark.xfail(
    strict=True,
    raises=pytest.fail.Exception,
    reason="klattwerk LIMITATIONS.md, Scientific limitations: sparse harmonics at high F0; "
    "low F1/F0 outside the anchor safe domain",
)
_KNOWN = {
    (165, 950, "i"): _IDENTIFICATION_LIMIT,
    (220, 950, "i"): _IDENTIFICATION_LIMIT,
    (220, 950, "u"): _IDENTIFICATION_LIMIT,
    (220, 1050, "i"): _IDENTIFICATION_LIMIT,
}


def _source_tilt_db(f0: float) -> float:
    """klattwerk TL for a render at this F0 (#750).

    Fitting tilt to the measured LTAS slope of 84 benchmark recordings (sustained-vowel,
    ptdb_tug, public-seed) gave 0 dB for all 44 with median F0 below 150 Hz and a
    0-8.8 dB interquartile range for the 40 above it. 6 dB is the anchor suite's tilt.
    """
    return 6.0 if f0 >= 150 else 0.0


_GRID = [
    pytest.param(f0, d, v, marks=_KNOWN.get((f0, d, v), ()))
    for f0, d, v in product((110, 165, 220), (950, 1050, 1150), "aiu")
]


@pytest.mark.parametrize("f0, dispersion, vowel", _GRID)
def test_round_trip(f0, dispersion, vowel, tmp_path):
    pytest.importorskip("klattwerk")
    params = sketch_from_targets(
        {"low": f0, "high": f0},
        {"low": dispersion, "high": dispersion},
        vowel=vowel,
        duration_s=1.5,
    )
    params = replace(params, tilt_db=_source_tilt_db(f0))
    wav = tmp_path / "sketch.wav"
    wav.write_bytes(render_sketch(params))
    result = analyze_file(wav, AnalysisConfig(enable_voice_quality_perception=False))
    measured = (
        result.pitch.median,
        result.formants.f1_median,
        result.formants.f2_median,
        result.formants.f3_median,
    )
    targets = (f0, *params.formants_hz[:3])
    errors = tuple(actual - target for actual, target in zip(measured, targets, strict=True))
    print(
        f"ROUND_TRIP {f0} {dispersion} {vowel}: "
        f"target={targets}, measured={measured}, error={errors}"
    )
    assert abs(errors[0]) <= 2
    tolerances = comparison_tolerances("klattwerk-anchors")
    failures = []
    for index in range(1, 4):
        allowed = tolerances[f"formants.f{index}_median"].allowed_delta(targets[index])
        if abs(errors[index]) > allowed:
            failures.append(f"F{index}: error {errors[index]:+.2f} Hz exceeds {allowed:g} Hz")
    if failures:
        pytest.fail("; ".join(failures))
