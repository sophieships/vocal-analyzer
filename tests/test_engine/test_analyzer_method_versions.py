"""Method versions name the analysis settings, never the branch one recording took (ADR 0013)."""

from dataclasses import replace

import pytest

from tests.test_cli.test_display import _comparison_rows, _make_result
from vocal_analyzer.engine.analyzer import (
    AnalysisConfig,
    analyze_workspace,
    prepare_analysis_workspace,
)
from vocal_analyzer.engine.method_versions import analysis_method_versions, method_version
from vocal_analyzer.models.results import AnalysisResult


def test_branches_inside_the_ceiling_search_leave_the_method_versions_unchanged(sine_200hz):
    config = AnalysisConfig()
    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="test.wav")
    # The search chose the ceiling; its surplus-pole retry also ran; it fell back to the
    # pitch heuristic, as it does when every corridor candidate fails.
    branches = [(True, False), (True, True), (False, False)]
    results = [
        analyze_workspace(
            replace(
                workspace,
                formant_analysis=replace(
                    workspace.formant_analysis,
                    ceiling_search_ran=searched,
                    reduced_order_search_ran=retried,
                ),
            ),
            config=config,
        )
        for searched, retried in branches
    ]

    stamps = [result.analysis_method_version for result in results]
    assert stamps[1] == stamps[0]
    assert stamps[2] == stamps[0]
    assert method_version(stamps[0], "formants.formant_dispersion_hz") == "9"
    assert method_version(stamps[0], "formants.f1_median") == "14"
    stored = [AnalysisResult.from_dict(result.to_dict()).formants for result in results]
    assert [(f.ceiling_search_ran, f.reduced_order_search_ran) for f in stored] == branches


def test_adopted_f4_refit_changes_f4_dispersion_and_vtl_under_the_same_versions(sine_200hz):
    from tests.test_engine.formant_helpers import _ConstantFormant

    config = AnalysisConfig(formant_mode="whole")
    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="test.wav")
    plain = replace(
        workspace.formant_analysis,
        formant=_ConstantFormant({1: 500.0, 2: 1500.0, 3: 2500.0, 4: 3300.0}),
        formant_ceiling_hz=5500.0,
    )
    refit = replace(plain, f4_formant=_ConstantFormant({4: 4000.0}))

    ordinary = analyze_workspace(replace(workspace, formant_analysis=plain), config=config)
    adopted = analyze_workspace(replace(workspace, formant_analysis=refit), config=config)

    saved = adopted.formants.whole_recording
    assert (saved.f1_median, saved.f2_median, saved.f3_median, saved.f4_median) == (
        500.0,
        1500.0,
        2500.0,
        4000.0,
    )
    # Least-squares slope of 500, 1500, 2500, 4000 Hz over indices 1-4 is 5750 / 5 Hz;
    # VTL is 35,000 / (2 x 1150) cm. With F4 at 3300 Hz the slope is 4700 / 5 = 940 Hz.
    assert (saved.formant_dispersion_hz, saved.vtl_cm) == (1150.0, 15.22)
    assert ordinary.formants.whole_recording.formant_dispersion_hz == 940.0
    assert adopted.analysis_method_version == ordinary.analysis_method_version
    stored = [AnalysisResult.from_dict(r.to_dict()).formants for r in (ordinary, adopted)]
    assert [f.f4_refit_adopted for f in stored] == [False, True]


def test_a_result_without_whole_recording_formants_records_no_adopted_f4_refit(sine_200hz):
    from tests.test_engine.formant_helpers import _ConstantFormant

    config = AnalysisConfig(formant_mode="per_vowel")
    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="test.wav")
    refit = replace(workspace.formant_analysis, f4_formant=_ConstantFormant({4: 4000.0}))

    result = analyze_workspace(replace(workspace, formant_analysis=refit), config=config)

    assert result.formants.whole_recording is None
    assert AnalysisResult.from_dict(result.to_dict()).formants.f4_refit_adopted is False


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        (
            AnalysisConfig(),
            {
                "formants.formant_dispersion_hz": "9",
                "formants.vtl_cm": "9",
                "formants.f1_median": "14",
                "formants.whole_recording.f3_median": "14",
                "formants.f4_median": "8",
                "formants.formant_ceiling_hz": "7",
                "voice_quality.corrected_h1_h2_db": "8",
                "voice_quality.h1_a3_db": "8",
                "f0_tilt_coherence.score": "7",
                "formants.per_vowel.aggregate.f2_median": "16",
                "formants.per_vowel.evidence.mean_stability": "9",
                "formants.per_vowel.vowel_segments.stability_score": "7",
                "formants.per_vowel.vowel_summaries.f2_std": "7",
            },
        ),
        *[
            (
                off,
                {
                    "formants.formant_dispersion_hz": "8",
                    "formants.vtl_cm": "8",
                    "formants.f1_median": "13",
                    "formants.whole_recording.f3_median": "13",
                    "formants.f4_median": "7",
                    "formants.formant_ceiling_hz": "6",
                    "voice_quality.corrected_h1_h2_db": "7",
                    "voice_quality.h1_a3_db": "7",
                    "f0_tilt_coherence.score": "6",
                    "formants.per_vowel.aggregate.f2_median": "15",
                    "formants.per_vowel.evidence.mean_stability": "8",
                    "formants.per_vowel.vowel_segments.stability_score": "6",
                    "formants.per_vowel.vowel_summaries.f2_std": "6",
                },
            )
            for off in (
                AnalysisConfig(optimize_formant_ceiling=False),
                # A fixed ceiling skips the search even with the search switched on.
                AnalysisConfig(optimize_formant_ceiling=True, max_formant=5500.0),
            )
        ],
    ],
    ids=["search", "search-off", "fixed-ceiling"],
)
def test_the_ceiling_search_setting_chooses_the_formant_methods(sine_200hz, config, expected):
    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="test.wav")
    versions = analyze_workspace(workspace, config=config).analysis_method_version

    assert {field: method_version(versions, field) for field in expected} == expected


@pytest.mark.parametrize(
    ("optimize", "flat", "whole"),
    [(True, "16", "14"), (False, "15", "13")],
    ids=["search", "search-off"],
)
def test_per_vowel_mode_stamps_the_flat_formants_with_the_per_vowel_method(
    sine_200hz, optimize, flat, whole
):
    config = AnalysisConfig(formant_mode="per_vowel", optimize_formant_ceiling=optimize)
    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="test.wav")
    versions = analyze_workspace(workspace, config=config).analysis_method_version

    assert method_version(versions, "formants.f1_median") == flat
    assert method_version(versions, "formants.whole_recording.f1_median") == whole


def test_comparison_marks_only_f1_to_f3_between_whole_and_per_vowel_formants():
    whole = _make_result()
    whole.formants.per_vowel = None
    whole.analysis_method_version = analysis_method_versions(
        ceiling_search=True, per_vowel_only=False
    )
    per_vowel = _make_result()
    per_vowel.formants.whole_recording = None
    per_vowel.analysis_method_version = analysis_method_versions(
        ceiling_search=True, per_vowel_only=True
    )

    rows = _comparison_rows(whole, per_vowel)

    assert [name for name, line in rows.items() if "Method" in line] == [
        "F1 median",
        "F2 median",
        "F3 median",
    ]
