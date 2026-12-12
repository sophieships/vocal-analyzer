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
    "sibilants.segment_count": "2",
    "sibilants.total_duration_s": "2",
    "formants.num_voiced_frames": "2",
    "formants.whole_recording.num_voiced_frames": "2",
    "raw_h1_h2_db": "2",
    "spectral_tilt": "2",
    "jitter_local_percent": "3",
    "shimmer_local_percent": "3",
    "harmonicity.mean_hnr_db": "3",
    "intensity.mean_db": "3",
    "voice_quality.cpps_db": "2",
    "voice_quality.alpha_ratio_db": "2",
    "voice_quality.hammarberg_index_db": "2",
    "voice_quality.spectral_slope_db_per_oct": "2",
    "audio_info.effective_bandwidth_hz": "2",
    "audio_info.estimated_snr_db": "2",
    "audio_info.noise_floor_dbfs": "2",
    "audio_info.spl_stability_db": "2",
    "center_of_gravity_hz": "5",
    "spread_hz": "5",
    "skewness": "5",
    "kurtosis": "5",
    "sibilants.wide_band.center_of_gravity_hz": "2",
    "sibilants.wide_band.spread_hz": "2",
    "sibilants.wide_band.skewness": "2",
    "sibilants.wide_band.kurtosis": "2",
    "corrected_h1_h2_db": "7",
    "h1_a3_db": "7",
    "resonance_scale.scale": "3",
    "resonance_scale.interval_low": "3",
    "resonance_scale.interval_high": "3",
    "resonance_scale.voiced_s": "3",
    "resonance_scale.fit_rms_db": "3",
    "resonance_scale.template_variety": "3",
    "formants.per_vowel.aggregate.f1_median": "15",
    "formants.per_vowel.aggregate.f2_median": "15",
    "formants.per_vowel.aggregate.f3_median": "15",
    "formants.per_vowel.evidence.segment_count": "8",
    "formants.per_vowel.evidence.vowel_class_count": "8",
    "formants.per_vowel.evidence.mean_stability": "8",
    "formants.formant_dispersion_hz": "8",
    "formants.vtl_cm": "8",
    "formants.f1_median": "13",
    "formants.f2_median": "13",
    "formants.f3_median": "13",
    "formants.f4_median": "7",
    "formants.formant_ceiling_hz": "6",
    "formants.whole_recording.f1_median": "13",
    "formants.whole_recording.f2_median": "13",
    "formants.whole_recording.f3_median": "13",
    "formants.whole_recording.f4_median": "7",
    "formants.whole_recording.formant_ceiling_hz": "6",
    "formants.whole_recording.formant_dispersion_hz": "8",
    "formants.whole_recording.vtl_cm": "8",
    "formants.per_vowel.formant_ceiling_hz": "6",
    "formants.per_vowel.vowel_segments.start_time": "6",
    "formants.per_vowel.vowel_segments.end_time": "6",
    "formants.per_vowel.vowel_segments.duration": "6",
    "formants.per_vowel.vowel_segments.f1": "6",
    "formants.per_vowel.vowel_segments.f2": "6",
    "formants.per_vowel.vowel_segments.f3": "6",
    "formants.per_vowel.vowel_segments.stability_score": "6",
    "formants.per_vowel.vowel_segments.vowel_class": "6",
    "formants.per_vowel.vowel_summaries.vowel_class": "6",
    "formants.per_vowel.vowel_summaries.count": "6",
    "formants.per_vowel.vowel_summaries.f1_median": "6",
    "formants.per_vowel.vowel_summaries.f2_median": "6",
    "formants.per_vowel.vowel_summaries.f3_median": "6",
    "formants.per_vowel.vowel_summaries.f1_std": "6",
    "formants.per_vowel.vowel_summaries.f2_std": "6",
    "f0_tilt_coherence.score": "6",
    "f0_tilt_coherence.classification": "6",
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
    assert report["analysis"]["analysis_method_version"] == METHOD_VERSIONS_WITHOUT_CEILING_SEARCH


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
        "formants.formant_dispersion_hz": "9",
        "formants.vtl_cm": "9",
        "formants.f1_median": "14",
        "formants.f2_median": "14",
        "formants.f3_median": "14",
    }
    assert report["provenance"]["rerun_of"] == "0123abcd"
