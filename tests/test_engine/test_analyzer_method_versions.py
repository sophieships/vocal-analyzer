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
    assert method_version(stamps[0], "formants.formant_dispersion_hz") == "4"
    assert method_version(stamps[0], "formants.f1_median") == "7"
    stored = [AnalysisResult.from_dict(result.to_dict()).formants for result in results]
    assert [(f.ceiling_search_ran, f.reduced_order_search_ran) for f in stored] == branches


@pytest.mark.parametrize(
    ("config", "expected"),
    [
        (
            AnalysisConfig(),
            {
                "formants.formant_dispersion_hz": "4",
                "formants.vtl_cm": "4",
                "formants.f1_median": "7",
                "formants.whole_recording.f3_median": "7",
                "formants.f4_median": "3",
                "formants.formant_ceiling_hz": "3",
                "voice_quality.corrected_h1_h2_db": "4",
                "voice_quality.h1_a3_db": "4",
                "f0_tilt_coherence.score": "3",
                "formants.per_vowel.aggregate.f2_median": "8",
                "formants.per_vowel.evidence.mean_stability": "5",
                "formants.per_vowel.vowel_segments.stability_score": "3",
                "formants.per_vowel.vowel_summaries.f2_std": "3",
            },
        ),
        *[
            (
                off,
                {
                    "formants.formant_dispersion_hz": "1",
                    "formants.vtl_cm": "1",
                    "formants.f1_median": "1",
                    "formants.whole_recording.f3_median": "1",
                    "formants.f4_median": "1",
                    "formants.formant_ceiling_hz": "1",
                    "voice_quality.corrected_h1_h2_db": "2",
                    "voice_quality.h1_a3_db": "2",
                    "f0_tilt_coherence.score": "1",
                    "formants.per_vowel.aggregate.f2_median": "4",
                    "formants.per_vowel.evidence.mean_stability": "3",
                    "formants.per_vowel.vowel_segments.stability_score": "1",
                    "formants.per_vowel.vowel_summaries.f2_std": "1",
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
    [(True, "8", "7"), (False, "4", "1")],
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
        "F1 median", "F2 median", "F3 median",
    ]
