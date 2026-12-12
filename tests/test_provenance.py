"""The provenance block the services layer writes beside each report (ADR 0004)."""

from pathlib import Path

from vocal_analyzer import pipeline
from vocal_analyzer.engine.analyzer import AnalysisConfig
from vocal_analyzer.engine.audio import load_audio
from vocal_analyzer.models.profiles import (
    BandOverride,
    profile_for,
    resolve_goal_profile,
)

REPO = Path(__file__).resolve().parents[1]
FIXTURE = REPO / "spikes/fixtures/cmu-slt-a0001.wav"

METHOD_VERSIONS_WITHOUT_CEILING_SEARCH = {
    "pitch.mean": "2",
    "pitch.median": "2",
    "pitch.min": "2",
    "pitch.max": "2",
    "pitch.std_dev": "2",
    "pitch.percentage_voiced": "2",
    "pitch.std_dev_semitones": "2",
    "pitch.effective_floor_hz": "2",
    "pitch.effective_ceiling_hz": "2",
    "pitch.p5_hz": "2",
    "pitch.p25_hz": "2",
    "pitch.p75_hz": "2",
    "pitch.p95_hz": "2",
    "pitch.iqr_hz": "2",
    "pitch.pitch_dynamism_quotient": "2",
    "pitch.range": "3",
    "center_of_gravity_hz": "4",
    "spread_hz": "4",
    "skewness": "4",
    "kurtosis": "4",
    "sibilants.wide_band.center_of_gravity_hz": "1",
    "sibilants.wide_band.spread_hz": "1",
    "sibilants.wide_band.skewness": "1",
    "sibilants.wide_band.kurtosis": "1",
    "corrected_h1_h2_db": "2",
    "h1_a3_db": "2",
    "resonance_scale.scale": "3",
    "resonance_scale.interval_low": "3",
    "resonance_scale.interval_high": "3",
    "resonance_scale.voiced_s": "3",
    "resonance_scale.fit_rms_db": "3",
    "resonance_scale.template_variety": "3",
    "formants.per_vowel.aggregate.f1_median": "4",
    "formants.per_vowel.aggregate.f2_median": "4",
    "formants.per_vowel.aggregate.f3_median": "4",
    "formants.per_vowel.evidence.segment_count": "3",
    "formants.per_vowel.evidence.vowel_class_count": "3",
    "formants.per_vowel.evidence.mean_stability": "3",
    "formants.formant_dispersion_hz": "1",
    "formants.vtl_cm": "1",
    "formants.f1_median": "1",
    "formants.f2_median": "1",
    "formants.f3_median": "1",
    "formants.f4_median": "1",
    "formants.formant_ceiling_hz": "1",
    "formants.whole_recording.f1_median": "1",
    "formants.whole_recording.f2_median": "1",
    "formants.whole_recording.f3_median": "1",
    "formants.whole_recording.f4_median": "1",
    "formants.whole_recording.formant_ceiling_hz": "1",
    "formants.whole_recording.formant_dispersion_hz": "1",
    "formants.whole_recording.vtl_cm": "1",
    "formants.per_vowel.formant_ceiling_hz": "1",
    "formants.per_vowel.vowel_segments.start_time": "1",
    "formants.per_vowel.vowel_segments.end_time": "1",
    "formants.per_vowel.vowel_segments.duration": "1",
    "formants.per_vowel.vowel_segments.f1": "1",
    "formants.per_vowel.vowel_segments.f2": "1",
    "formants.per_vowel.vowel_segments.f3": "1",
    "formants.per_vowel.vowel_segments.stability_score": "1",
    "formants.per_vowel.vowel_segments.vowel_class": "1",
    "formants.per_vowel.vowel_summaries.vowel_class": "1",
    "formants.per_vowel.vowel_summaries.count": "1",
    "formants.per_vowel.vowel_summaries.f1_median": "1",
    "formants.per_vowel.vowel_summaries.f2_median": "1",
    "formants.per_vowel.vowel_summaries.f3_median": "1",
    "formants.per_vowel.vowel_summaries.f1_std": "1",
    "formants.per_vowel.vowel_summaries.f2_std": "1",
    "f0_tilt_coherence.score": "4",
    "f0_tilt_coherence.classification": "4",
}


def _report(config, provenance):
    profile = resolve_goal_profile(
        profile_for("feminine_reference"),
        {"pitch": BandOverride(low=160, high=None)},
        show_classification=True,
    )
    return pipeline.run_analysis_pipeline(
        load_audio(FIXTURE),
        config=config,
        profile=profile,
        show_classification=True,
        analysis_settings={"pitch_floor": 75.0, "model": "small"},
        capabilities=pipeline.PipelineCapabilities(),
        provenance=provenance,
    ).report


def test_pipeline_report_carries_the_provenance_block_beside_analysis():
    report = _report(
        AnalysisConfig(optimize_formant_ceiling=False),
        pipeline.ProvenanceInput(
            runtime={
                "kind": "installed",
                "package_version": "0.2.0",
                "revision": None,
                "revision_source": "none",
            },
            input_sha256="a" * 64,
            profile_overrides={"pitch": BandOverride(low=160, high=None)},
        ),
    )

    assert report["provenance"] == {
        "method_versions": METHOD_VERSIONS_WITHOUT_CEILING_SEARCH,
        "analysis_settings": {"pitch_floor": 75.0, "model": "small"},
        "input_sha256": "a" * 64,
        "stored_sha256": None,
        "runtime": {
            "kind": "installed",
            "package_version": "0.2.0",
            "revision": None,
            "revision_source": "none",
        },
        "profile": {
            "key": "feminine_reference",
            "target_bands": {
                "pitch": {"low": 160, "high": 255},
                "resonance": {"low": 1175, "high": 1300},
                "expressiveness": {"low": 3.0, "high": 6.0},
            },
            "target_directions": {"pitch": "up", "resonance": "up", "expressiveness": "center"},
            "overrides": {"pitch": {"low": 160, "high": None}},
        },
    }
    # The engine's own map keeps being written, with absent fields reading as "1".
    assert "formants.vtl_cm" not in report["analysis"]["analysis_method_version"]


def test_ceiling_search_method_versions_follow_the_setting_and_a_rerun_is_recorded():
    report = _report(
        AnalysisConfig(optimize_formant_ceiling=True),
        pipeline.ProvenanceInput(runtime={"kind": "installed"}, rerun_of="0123abcd"),
    )

    versions = report["provenance"]["method_versions"]
    assert {
        key: versions[key]
        for key in (
            "formants.formant_dispersion_hz",
            "formants.vtl_cm",
            "formants.f1_median",
            "formants.f2_median",
            "formants.f3_median",
        )
    } == {
        "formants.formant_dispersion_hz": "5",
        "formants.vtl_cm": "5",
        "formants.f1_median": "7",
        "formants.f2_median": "7",
        "formants.f3_median": "7",
    }
    assert report["provenance"]["rerun_of"] == "0123abcd"
