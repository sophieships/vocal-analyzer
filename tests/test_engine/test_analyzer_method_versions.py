"""Method provenance from the analyzer's executed formant-search path."""

from dataclasses import replace
from pathlib import Path

import pytest

import vocal_analyzer.engine.analyzer as analyzer_module
from tests.test_cli.test_display import _comparison_rows, _make_result
from vocal_analyzer.engine.analyzer import (
    AnalysisConfig,
    analyze_workspace,
    prepare_analysis_workspace,
)
from vocal_analyzer.engine.method_versions import analysis_method_versions
from vocal_analyzer.models.results import FormantResult, WholeRecordingFormantAnalysis


@pytest.mark.parametrize("whole", [True, False])
@pytest.mark.parametrize("expanded_search", [True, False])
def test_per_vowel_method_version_does_not_relabel_whole_recording(
    sine_200hz, monkeypatch, whole, expanded_search
):
    from vocal_analyzer.engine.method_versions import method_version
    from vocal_analyzer.models.results import FormantAggregate, PerVowelFormantAnalysis

    formants = FormantResult(
        whole_recording=WholeRecordingFormantAnalysis(400, 1500, 2500, 10) if whole else None,
        per_vowel=PerVowelFormantAnalysis(FormantAggregate(450, 1550, 2550)),
    )
    monkeypatch.setattr(analyzer_module, "extract_formants", lambda *args, **kwargs: formants)
    config = AnalysisConfig(optimize_formant_ceiling=expanded_search)
    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="test.wav")
    workspace = replace(
        workspace,
        formant_analysis=replace(
            workspace.formant_analysis, reduced_order_search_ran=expanded_search
        ),
    )
    result = analyze_workspace(workspace, config=config)
    versions = result.analysis_method_version
    per_vowel_f1 = "formants.per_vowel.aggregate.f1_median"
    assert method_version(versions, per_vowel_f1) == ("6" if expanded_search else "4")
    expected = ("5" if whole else "6") if expanded_search else ("1" if whole else "4")
    assert method_version(versions, "formants.f1_median") == expected
    assert method_version(versions, "formants.formant_dispersion_hz") == (
        "3" if expanded_search else "1"
    )


@pytest.mark.parametrize(
    ("config", "searched", "expanded_search"),
    [
        (AnalysisConfig(optimize_formant_ceiling=True), True, False),
        (AnalysisConfig(optimize_formant_ceiling=True), True, True),
        (AnalysisConfig(optimize_formant_ceiling=False), False, False),
        # A fixed ceiling skips the search even with the search switched on.
        (AnalysisConfig(optimize_formant_ceiling=True, max_formant=5500.0), False, False),
    ],
)
def test_ceiling_search_stamps_the_corrected_formant_method(
    sine_200hz, config, searched, expanded_search
):
    from vocal_analyzer.engine.method_versions import method_version

    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="test.wav")
    if expanded_search:
        workspace = replace(
            workspace,
            formant_analysis=replace(workspace.formant_analysis, reduced_order_search_ran=True),
        )
    result = analyze_workspace(workspace, config=config)
    versions = result.analysis_method_version
    resonance_method = "3" if expanded_search else ("2" if searched else "1")
    assert method_version(versions, "formants.formant_dispersion_hz") == resonance_method
    assert method_version(versions, "formants.vtl_cm") == resonance_method
    for i in (1, 2, 3):
        formant_method = "5" if expanded_search else ("3" if searched else "1")
        assert method_version(versions, f"formants.f{i}_median") == formant_method
    for field in ("formants.f4_median", "formants.formant_ceiling_hz"):
        assert method_version(versions, field) == ("2" if expanded_search else "1")
    for field in ("voice_quality.corrected_h1_h2_db", "voice_quality.h1_a3_db"):
        assert method_version(versions, field) == ("3" if expanded_search else "2")
    assert method_version(versions, "f0_tilt_coherence.score") == ("2" if expanded_search else "1")
    for field, previous, expanded in (
        ("formants.per_vowel.aggregate.f2_median", "4", "6"),
        ("formants.per_vowel.evidence.mean_stability", "3", "4"),
        ("formants.per_vowel.vowel_segments.stability_score", "1", "2"),
        ("formants.per_vowel.vowel_summaries.f2_std", "1", "2"),
    ):
        assert method_version(versions, field) == (expanded if expanded_search else previous)


def test_expanded_search_comparison_distinguishes_whole_from_per_vowel_formants():
    whole = _make_result()
    whole.formants.per_vowel = None
    whole.analysis_method_version = analysis_method_versions(
        ceiling_search_ran=True,
        reduced_order_search_ran=True,
        f4_refit_adopted=False,
        per_vowel_only=False,
    )
    per_vowel = _make_result()
    per_vowel.formants.whole_recording = None
    per_vowel.analysis_method_version = analysis_method_versions(
        ceiling_search_ran=True,
        reduced_order_search_ran=True,
        f4_refit_adopted=False,
        per_vowel_only=True,
    )

    rows = _comparison_rows(whole, per_vowel)

    assert [name for name, line in rows.items() if "Method" in line] == [
        "F1 median", "F2 median", "F3 median",
    ]


@pytest.mark.parametrize("expanded_search", [True, False])
def test_adopted_f4_refit_changes_f4_and_the_measurements_built_on_it(sine_200hz, expanded_search):
    from tests.test_engine.formant_helpers import _ConstantFormant
    from vocal_analyzer.engine.method_versions import method_version

    config = AnalysisConfig(formant_mode="whole")
    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="test.wav")
    plain = replace(
        workspace.formant_analysis,
        formant=_ConstantFormant({1: 500.0, 2: 1500.0, 3: 2500.0, 4: 3300.0}),
        formant_ceiling_hz=5500.0,
        reduced_order_search_ran=expanded_search,
    )
    refit = replace(plain, f4_formant=_ConstantFormant({4: 4000.0}))

    ordinary = analyze_workspace(replace(workspace, formant_analysis=plain), config=config)
    adopted = analyze_workspace(replace(workspace, formant_analysis=refit), config=config)

    saved = adopted.formants.whole_recording
    assert (saved.f1_median, saved.f2_median, saved.f3_median, saved.f4_median) == (
        500.0, 1500.0, 2500.0, 4000.0,
    )
    # Least-squares slope of 500, 1500, 2500, 4000 Hz over indices 1-4 is 5750 / 5 Hz;
    # VTL is 35,000 / (2 x 1150) cm. With F4 at 3300 Hz the slope is 4700 / 5 = 940 Hz.
    assert (saved.formant_dispersion_hz, saved.vtl_cm) == (1150.0, 15.22)
    assert ordinary.formants.whole_recording.formant_dispersion_hz == 940.0
    before, after = ordinary.analysis_method_version, adopted.analysis_method_version
    assert {
        field
        for field in before.keys() | after.keys()
        if method_version(before, field) != method_version(after, field)
    } == {
        f"{prefix}.{field}"
        for prefix in ("formants", "formants.whole_recording")
        for field in ("f4_median", "formant_dispersion_hz", "vtl_cm")
    }


def test_adopted_f4_refit_leaves_a_per_vowel_only_result_unstamped(sine_200hz, monkeypatch):
    from tests.test_engine.formant_helpers import _ConstantFormant
    from vocal_analyzer.engine.method_versions import method_version
    from vocal_analyzer.models.results import FormantAggregate, PerVowelFormantAnalysis

    formants = FormantResult(per_vowel=PerVowelFormantAnalysis(FormantAggregate(450, 1550, 2550)))
    monkeypatch.setattr(analyzer_module, "extract_formants", lambda *args, **kwargs: formants)
    config = AnalysisConfig()
    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="test.wav")
    refit = replace(
        workspace.formant_analysis,
        ceiling_search_ran=True,
        reduced_order_search_ran=False,
        f4_formant=_ConstantFormant({4: 4000.0}),
    )

    result = analyze_workspace(replace(workspace, formant_analysis=refit), config=config)

    versions = result.analysis_method_version
    assert [
        method_version(versions, f"{prefix}.{field}")
        for prefix in ("formants", "formants.whole_recording")
        for field in ("f4_median", "formant_dispersion_hz", "vtl_cm")
    ] == ["1", "2", "2", "1", "1", "1"]


SPEECH_WAV = Path(__file__).resolve().parents[2] / "spikes" / "fixtures" / "cmu-slt-a0001.wav"


def test_rejected_f4_refit_keeps_the_method_stamps_and_the_rating(monkeypatch):
    from vocal_analyzer.engine import formant_scoring
    from vocal_analyzer.engine.analyzer import analyze_sound
    from vocal_analyzer.engine.audio import load_audio
    from vocal_analyzer.perception.pvqd_voice_quality import (
        _load_default_pvqd_voice_quality_artifact,
        load_pvqd_voice_quality_artifact,
        predict_pvqd_voice_quality,
    )

    _load_default_pvqd_voice_quality_artifact.cache_clear()
    artifact = load_pvqd_voice_quality_artifact()
    sound = load_audio(SPEECH_WAV)
    ordinary = analyze_sound(sound, file_path=str(SPEECH_WAV))
    refits = []

    def reject(best, refit, voiced_times, *, in_band):
        refits.append(refit.formant)
        return False

    monkeypatch.setattr(
        formant_scoring, "_has_broad_f4", lambda best, voiced_times, *, in_band: True
    )
    monkeypatch.setattr(formant_scoring, "_adopt_f4_refit", reject)
    rejected = analyze_sound(sound, file_path=str(SPEECH_WAV))

    assert len(refits) == 1
    assert rejected.formants == ordinary.formants
    assert rejected.analysis_method_version == ordinary.analysis_method_version
    prediction = predict_pvqd_voice_quality(rejected, artifact)
    assert prediction is not None
    assert prediction.evidence_status == "externally_validated"
