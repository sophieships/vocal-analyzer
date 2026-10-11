from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

from benchmarks import f1_bias_survey as survey
from vocal_analyzer.engine.analyzer import AnalysisConfig, analyze_file
from vocal_analyzer.synthesis import render_sketch, sketch_from_targets


def _sweep(points: dict[float, list[float]]) -> list[dict[str, Any]]:
    return [{"value": value, "errors_hz": errors} for value, errors in points.items()]


# Production ceiling 5500 Hz: only the 1600 Hz pre-emphasis brings F1 inside 80 Hz
# while F2 and F3 stay inside their bounds; 6 formants and the 5000 Hz ceiling lose F3.
LOST_ONLY_TO_PRE_EMPHASIS: dict[str, Any] = {
    "label": "165/1150/i",
    "inside_safe_domain": True,
    "bounds_hz": [80.0, 120.0, 150.0],
    "production": {
        "ceiling_hz": 5500.0,
        "max_number_of_formants": 5.0,
        "window_length_s": 0.025,
        "pre_emphasis_from_hz": 50.0,
    },
    "sweeps": {
        "ceiling_hz": _sweep(
            {
                5000.0: [70.0, 10.0, -400.0],
                5500.0: [95.0, -38.0, -57.0],
                6000.0: [90.0, -30.0, -40.0],
            }
        ),
        "max_number_of_formants": _sweep({5.0: [95.0, -38.0, -57.0], 6.0: [60.0, -600.0, -590.0]}),
        "window_length_s": _sweep({0.025: [95.0, -38.0, -57.0], 0.05: [93.0, -37.0, -56.0]}),
        "pre_emphasis_from_hz": _sweep(
            {50.0: [95.0, -38.0, -57.0], 800.0: [12.0, -30.0, -34.0], 1600.0: [-4.0, -11.0, 3.0]}
        ),
    },
}
# Production ceiling 5000 Hz: a 5500 Hz ceiling or 800 Hz pre-emphasis fixes it;
# 1600 Hz pre-emphasis loses F3.
FIXED_BY_CEILING_TOO: dict[str, Any] = {
    "label": "220/1050/a",
    "inside_safe_domain": True,
    "bounds_hz": [80.0, 120.0, 150.0],
    "production": {
        "ceiling_hz": 5000.0,
        "max_number_of_formants": 5.0,
        "window_length_s": 0.025,
        "pre_emphasis_from_hz": 50.0,
    },
    "sweeps": {
        "ceiling_hz": _sweep({5000.0: [85.0, 21.0, -19.0], 5500.0: [76.0, 8.0, -3.0]}),
        "max_number_of_formants": _sweep({5.0: [85.0, 21.0, -19.0], 6.0: [50.0, -30.0, -620.0]}),
        "window_length_s": _sweep({0.025: [85.0, 21.0, -19.0], 0.05: [86.0, 20.0, -19.0]}),
        "pre_emphasis_from_hz": _sweep(
            {50.0: [85.0, 21.0, -19.0], 800.0: [52.0, -1.0, -11.0], 1600.0: [33.0, -17.0, -700.0]}
        ),
    },
}


def _outside_safe_domain() -> dict[str, Any]:
    row = copy.deepcopy(LOST_ONLY_TO_PRE_EMPHASIS)
    row["label"] = "230/1150/i"
    row["inside_safe_domain"] = False
    return row


def test_parameter_effects_skip_values_that_lose_f2_or_f3() -> None:
    effects = survey.parameter_effects(LOST_ONLY_TO_PRE_EMPHASIS)

    assert effects == [
        survey.ParameterEffect("ceiling_hz", 5500.0, 70.0, 95.0, 6000.0, 90.0, False),
        survey.ParameterEffect("max_number_of_formants", 5.0, 60.0, 95.0, 5.0, 95.0, False),
        survey.ParameterEffect("window_length_s", 0.025, 93.0, 95.0, 0.05, 93.0, False),
        survey.ParameterEffect("pre_emphasis_from_hz", 50.0, -4.0, 95.0, 1600.0, -4.0, True),
    ]


def test_summary_counts_only_biased_renders_inside_the_safe_domain() -> None:
    rows = [LOST_ONLY_TO_PRE_EMPHASIS, FIXED_BY_CEILING_TOO, _outside_safe_domain()]

    summaries = survey.summarize(rows)

    assert summaries == [
        survey.ParameterSummary("ceiling_hz", 2, 1, 7.0, ()),
        survey.ParameterSummary("max_number_of_formants", 2, 0, 0.0, ()),
        survey.ParameterSummary("window_length_s", 2, 0, 1.0, ()),
        survey.ParameterSummary("pre_emphasis_from_hz", 2, 2, 62.0, (800.0,)),
    ]
    assert survey.explaining_parameter(summaries) == "pre_emphasis_from_hz"


def test_explaining_parameter_breaks_ties_by_reduction_and_needs_a_fix() -> None:
    tied = [
        survey.ParameterSummary("ceiling_hz", 3, 2, 9.0, ()),
        survey.ParameterSummary("pre_emphasis_from_hz", 3, 2, 40.0, ()),
    ]
    unfixed = [survey.ParameterSummary("window_length_s", 3, 0, 2.0, ())]

    assert survey.explaining_parameter(tied) == "pre_emphasis_from_hz"
    assert survey.explaining_parameter(unfixed) is None


def test_parameter_table_names_the_explaining_setting() -> None:
    table = survey.render_parameter_table([LOST_ONLY_TO_PRE_EMPHASIS, FIXED_BY_CEILING_TOO])

    assert "| ceiling_hz | 2 | 1 | 7 | none |" in table
    assert "| pre_emphasis_from_hz | 2 | 2 | 62 | 800 |" in table
    assert table.endswith("Setting that explains the bias: pre_emphasis_from_hz.\n")


def test_production_column_matches_analyze_file(tmp_path: Path) -> None:
    pytest.importorskip("klattwerk")
    tract = survey.Tract(1150.0, "i")
    params = sketch_from_targets(
        {"low": 165.0, "high": 165.0}, {"low": 1150.0, "high": 1150.0}, vowel="i", duration_s=1.5
    )
    wav = tmp_path / "sketch.wav"
    wav.write_bytes(render_sketch(params))
    result = analyze_file(wav, AnalysisConfig(enable_voice_quality_perception=False))

    row = survey.survey_render(165.0, tract)

    assert row["production"]["ceiling_hz"] == result.formants.whole_recording.formant_ceiling_hz
    expected = [
        result.formants.f1_median - params.formants_hz[0],
        result.formants.f2_median - params.formants_hz[1],
        result.formants.f3_median - params.formants_hz[2],
    ]
    assert survey.production_errors(row) == pytest.approx(expected, abs=0.01)
