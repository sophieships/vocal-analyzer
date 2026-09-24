"""Tests for the analysis orchestrator."""

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import parselmouth
import pytest

import vocal_analyzer.engine.analyzer as analyzer_module
import vocal_analyzer.engine.native_inference as native_inference
from vocal_analyzer.engine.analyzer import (
    AnalysisConfig,
    analyze_file,
    analyze_sound,
    analyze_workspace,
    prepare_analysis_workspace,
)
from vocal_analyzer.engine.audio import AudioTooShortError, UnusableAudioError
from vocal_analyzer.engine.method_versions import ANALYSIS_METHOD_VERSIONS
from vocal_analyzer.engine.pitch import PitchFrameTrack, VoicedFrameInfo
from vocal_analyzer.engine.sibilants import WordGatedSibilantOutcome
from vocal_analyzer.models.results import (
    AudioInfo,
    FormantResult,
    HarmonicityResult,
    IntensityResult,
    PitchResult,
    SibilantResult,
    VoiceQualityPerceptionResult,
    VoiceQualityResult,
    WholeRecordingFormantAnalysis,
)
from vocal_analyzer.models.timeline import PhoneSegment
from vocal_analyzer.models.transcription import TranscriptSegment
from vocal_analyzer.perception.pvqd_voice_quality import PVQDArtifactError


@pytest.fixture(scope="module")
def sine_200hz() -> parselmouth.Sound:
    """Module-scoped 1.5-second 200 Hz sine for analyzer integration tests.

    The analyzer's minimum accepted duration is one second. This keeps a
    half-second margin while retaining the original 44.1 kHz sample rate;
    explicit short-duration and low-sample-rate boundary tests use their own
    fixtures below. Read-only: prepare/analyze build preprocessed copies.
    """
    sr = 44100
    duration = 1.5
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = np.sin(2 * np.pi * 200 * t)
    return parselmouth.Sound(samples, sampling_frequency=sr)


@pytest.fixture(scope="module")
def sine_200hz_workspace(sine_200hz: parselmouth.Sound):
    """One prepared workspace shared by tests that only vary the analyze stage.

    ``prepare_analysis_workspace`` is the heavy Praat half (~50% of an
    ``analyze_sound`` call). ``analyze_workspace`` reads but never mutates the
    workspace, so evidence-reason and read-only field tests that use the
    default prepare config can share this one workspace and call
    ``analyze_workspace(...)`` with their own analyze-stage config, instead of
    re-running the full pipeline per test.
    """
    return prepare_analysis_workspace(sine_200hz, config=AnalysisConfig())


@pytest.fixture(scope="module")
def default_sine_result(sine_200hz_workspace):
    """One default-config ``AnalysisResult`` shared by read-only field tests."""
    return analyze_workspace(sine_200hz_workspace, config=AnalysisConfig())


def test_full_analysis_pipeline(sine_200hz: parselmouth.Sound):
    result = analyze_sound(sine_200hz, file_path="test.wav")

    assert result.audio_info.duration_seconds > 0
    assert result.pitch.median > 0
    assert result.pitch.percentage_voiced > 0
    # HNR may be 0 for pure sine, just check it exists
    assert isinstance(result.harmonicity.mean_hnr_db, float)
    assert result.intensity is not None
    assert result.intensity.mean_db is not None
    assert result.voice_quality is not None
    assert result.spectral_tilt == result.voice_quality.raw_h1_h2_db
    assert result.voiced_times is not None
    assert len(result.voiced_times) > 0
    assert result.timestamp  # should be set


def test_prepared_workspace_matches_public_analyze_sound_output(
    sine_200hz: parselmouth.Sound,
) -> None:
    config = AnalysisConfig(adaptive_pitch=False, optimize_formant_ceiling=False)

    direct = analyze_sound(sine_200hz, config=config, file_path="test.wav")
    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="test.wav")
    prepared = analyze_workspace(workspace, config=config)

    direct_payload = direct.to_dict()
    prepared_payload = prepared.to_dict()
    direct_payload.pop("timestamp", None)
    prepared_payload.pop("timestamp", None)

    assert prepared_payload == direct_payload
    assert workspace.original_sound is sine_200hz
    assert workspace.pitch_frame_track.frequencies_hz.size == workspace.voiced_info.total_frames
    assert workspace.formant_analysis is not None
    json.dumps(prepared_payload)


def test_analyze_workspace_attaches_voice_quality_perception_when_enabled(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = AnalysisConfig(adaptive_pitch=False, optimize_formant_ceiling=False)
    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="test.wav")
    expected = VoiceQualityPerceptionResult(
        severity=12.0,
        roughness=13.0,
        breathiness=14.0,
        strain=15.0,
        uncertainty_mae=6.0,
        model_name="pvqd-voice-quality",
        model_version="pvqd-perception-v1",
    )

    def fake_predict(result):
        assert result.voice_quality_perception is None
        return expected

    monkeypatch.setattr(analyzer_module, "predict_pvqd_voice_quality", fake_predict)

    result = analyze_workspace(workspace, config=config)

    assert result.voice_quality_perception is expected


def test_analyze_workspace_skips_voice_quality_perception_when_disabled(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = AnalysisConfig(
        adaptive_pitch=False,
        optimize_formant_ceiling=False,
        enable_voice_quality_perception=False,
    )
    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="test.wav")

    def fail_predict(_result):
        raise AssertionError("voice-quality perception should be gated off")

    monkeypatch.setattr(analyzer_module, "predict_pvqd_voice_quality", fail_predict)

    result = analyze_workspace(workspace, config=config)

    assert result.voice_quality_perception is None


def test_analyze_workspace_isolates_voice_quality_perception_failure(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    config = AnalysisConfig(adaptive_pitch=False, optimize_formant_ceiling=False)
    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="test.wav")

    def fail_predict(_result):
        raise ValueError("schema mismatch")

    monkeypatch.setattr(analyzer_module, "predict_pvqd_voice_quality", fail_predict)

    with caplog.at_level("ERROR"):
        result = analyze_workspace(workspace, config=config)

    assert result.voice_quality_perception is None
    # A runtime domain prediction failure is surfaced distinctly, with file
    # context in the log, rather than being indistinguishable from "no model".
    assert "PVQD voice-quality perception prediction failed for test.wav" in caplog.text
    evidence = result.metric_evidence["voice_quality_perception"]
    assert evidence.confidence == "unavailable"
    assert evidence.reasons == ("perception_prediction_failed",)
    # The failure is also surfaced as a user-facing measurement warning, not
    # just a structured evidence reason, so CLI/web render it.
    assert analyzer_module.VOICE_QUALITY_PERCEPTION_FAILED_WARNING in result.measurement_warnings


def test_analyze_workspace_flags_missing_voice_quality_perception_artifact(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = AnalysisConfig(adaptive_pitch=False, optimize_formant_ceiling=False)
    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="test.wav")

    # ``predict_pvqd_voice_quality`` returns None when no artifact is installed.
    monkeypatch.setattr(analyzer_module, "predict_pvqd_voice_quality", lambda _result: None)

    result = analyze_workspace(workspace, config=config)

    assert result.voice_quality_perception is None
    evidence = result.metric_evidence["voice_quality_perception"]
    assert evidence.confidence == "unavailable"
    assert evidence.reasons == ("perception_artifact_missing",)
    # A missing artifact is a benign, expected configuration — not a runtime
    # failure — so it must NOT raise a user-facing measurement warning.
    assert (
        analyzer_module.VOICE_QUALITY_PERCEPTION_FAILED_WARNING not in result.measurement_warnings
    )


def test_analyze_workspace_flags_invalid_voice_quality_perception_artifact(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    config = AnalysisConfig(adaptive_pitch=False, optimize_formant_ceiling=False)
    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="bad.wav")

    def raise_artifact_error(_result):
        raise PVQDArtifactError("corrupt artifact")

    monkeypatch.setattr(analyzer_module, "predict_pvqd_voice_quality", raise_artifact_error)

    with caplog.at_level("ERROR"):
        result = analyze_workspace(workspace, config=config)

    assert result.voice_quality_perception is None
    assert "PVQD voice-quality perception artifact is invalid for bad.wav" in caplog.text
    evidence = result.metric_evidence["voice_quality_perception"]
    assert evidence.confidence == "unavailable"
    assert evidence.reasons == ("perception_artifact_invalid",)
    # A present-but-corrupt artifact is a runtime failure too, so it also adds
    # the user-facing measurement warning.
    assert analyzer_module.VOICE_QUALITY_PERCEPTION_FAILED_WARNING in result.measurement_warnings


def test_analyze_workspace_flags_disabled_voice_quality_perception(
    sine_200hz: parselmouth.Sound,
) -> None:
    config = AnalysisConfig(
        adaptive_pitch=False,
        optimize_formant_ceiling=False,
        enable_voice_quality_perception=False,
    )
    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="test.wav")

    result = analyze_workspace(workspace, config=config)

    assert result.voice_quality_perception is None
    evidence = result.metric_evidence["voice_quality_perception"]
    assert evidence.confidence == "unavailable"
    assert evidence.reasons == ("perception_disabled",)
    # Perception being disabled is a benign configuration, not a runtime
    # failure, so it must NOT raise a user-facing measurement warning.
    assert (
        analyzer_module.VOICE_QUALITY_PERCEPTION_FAILED_WARNING not in result.measurement_warnings
    )


def test_analyze_workspace_omits_perception_evidence_on_success(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A successful prediction carries its own metadata; no unavailable signal
    # is recorded, so an absent evidence entry unambiguously means "available".
    config = AnalysisConfig(adaptive_pitch=False, optimize_formant_ceiling=False)
    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="test.wav")
    expected = VoiceQualityPerceptionResult(
        severity=12.0,
        roughness=13.0,
        breathiness=14.0,
        strain=15.0,
        uncertainty_mae=6.0,
        model_name="pvqd-voice-quality",
        model_version="pvqd-perception-v1",
    )
    monkeypatch.setattr(analyzer_module, "predict_pvqd_voice_quality", lambda _result: expected)

    result = analyze_workspace(workspace, config=config)

    assert result.voice_quality_perception is expected
    assert "voice_quality_perception" not in result.metric_evidence


@pytest.mark.parametrize("method", ["energy", "off", "word_gated"])
def test_analysis_config_accepts_sibilant_methods(method: str) -> None:
    assert AnalysisConfig(sibilant_method=method).sibilant_method == method


def test_analysis_config_rejects_unknown_sibilant_method() -> None:
    with pytest.raises(ValueError, match="sibilant_method must be one of"):
        AnalysisConfig(sibilant_method="allosaurus")


def test_analyze_workspace_prefers_phone_gated_sibilants_when_available(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = AnalysisConfig(sibilant_method="word_gated")
    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="test.wav")
    phone_result = SibilantResult(
        center_of_gravity_hz=6500.0,
        spread_hz=700.0,
        skewness=0.1,
        kurtosis=2.5,
        segment_count=3,
        total_duration_s=0.12,
        method="phone_gated",
    )

    def fake_phone_gated(*_args, **_kwargs):
        return WordGatedSibilantOutcome(phone_result, "ok")

    monkeypatch.setattr(
        analyzer_module,
        "extract_sibilant_moments_phone_gated",
        fake_phone_gated,
    )

    result = analyze_workspace(
        workspace,
        config=config,
        transcript_segments=[],
        aligned_phone_segments=[PhoneSegment(label="S", start=0.1, end=0.2)],
    )

    assert result.sibilants is phone_result
    assert result.metric_evidence["sibilants"].confidence == "high"
    assert result.metric_evidence["sibilants"].reasons == ("phone_gated",)


def test_analyze_workspace_empty_aligned_phones_falls_back_to_word_gated(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = AnalysisConfig(sibilant_method="word_gated")
    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="test.wav")

    def fail_phone_gated(*_args, **_kwargs):
        raise AssertionError("empty aligned_phone_segments should not dispatch")

    def fake_word_gated(*_args, **_kwargs):
        return WordGatedSibilantOutcome(None, "no_sibilant_words")

    monkeypatch.setattr(
        analyzer_module,
        "extract_sibilant_moments_phone_gated",
        fail_phone_gated,
    )
    monkeypatch.setattr(
        analyzer_module,
        "extract_sibilant_moments_word_gated",
        fake_word_gated,
    )

    result = analyze_workspace(
        workspace,
        config=config,
        transcript_segments=[TranscriptSegment(text="cat", start=0.1, end=0.2)],
        aligned_phone_segments=[],
    )

    assert result.sibilants is None
    assert result.metric_evidence["sibilants"].reasons == ("no_sibilant_words_in_transcript",)


def test_analyze_workspace_nonempty_aligned_phones_take_precedence(
    sine_200hz: parselmouth.Sound,
) -> None:
    config = AnalysisConfig(sibilant_method="word_gated")
    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="test.wav")

    result = analyze_workspace(
        workspace,
        config=config,
        transcript_segments=[TranscriptSegment(text="see", start=0.1, end=0.2)],
        aligned_phone_segments=[PhoneSegment(label="AA", start=0.1, end=0.2)],
    )

    assert result.sibilants is None
    assert result.metric_evidence["sibilants"].reasons == ("no_sibilant_phones_in_alignment",)


@pytest.mark.parametrize("method", ["off", "cosine"])
def test_analysis_config_accepts_speaker_similarity_methods(method: str) -> None:
    config = AnalysisConfig(speaker_similarity_method=method)
    assert config.speaker_similarity_method == method


def test_analysis_config_defaults_speaker_similarity_to_off() -> None:
    config = AnalysisConfig()
    assert config.speaker_similarity_method == "off"
    assert config.speaker_reference_name is None


def test_analysis_config_rejects_unknown_speaker_similarity_method() -> None:
    with pytest.raises(ValueError, match="speaker_similarity_method must be one of"):
        AnalysisConfig(speaker_similarity_method="on")


def test_analysis_config_rejects_blank_speaker_reference_name() -> None:
    with pytest.raises(
        ValueError, match="speaker_reference_name must be a non-empty string or None"
    ):
        AnalysisConfig(speaker_reference_name="")


def test_analysis_config_accepts_named_speaker_reference() -> None:
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )
    assert config.speaker_reference_name == "my_target"


@pytest.mark.parametrize(
    "bad_name",
    [
        "Foo Bar",  # spaces + uppercase
        "../escape",  # path traversal
        ".dotfile",  # dotfile
        "has/slash",  # path separator
        "a" * 65,  # exceeds length cap
    ],
)
def test_analysis_config_rejects_unsanitisable_reference_name(bad_name: str) -> None:
    with pytest.raises(ValueError, match="speaker_reference_name invalid"):
        AnalysisConfig(
            speaker_similarity_method="cosine",
            speaker_reference_name=bad_name,
        )


def test_build_measurement_warnings_respects_scientific_thresholds() -> None:
    warnings = analyzer_module._build_measurement_warnings(
        pitch_median_hz=210.0,
        f1_median_hz=240.0,
        has_voice_quality=True,
        sample_rate_hz=44_100,
    )

    assert any("High F0" in warning for warning in warnings)
    assert any("above 175 Hz" in warning for warning in warnings)
    assert any("source-filter coupling" in warning for warning in warnings)


def test_build_measurement_warnings_skips_untriggered_conditions() -> None:
    warnings = analyzer_module._build_measurement_warnings(
        pitch_median_hz=150.0,
        f1_median_hz=400.0,
        has_voice_quality=False,
        sample_rate_hz=44_100,
    )

    assert warnings == []


def test_build_measurement_warnings_high_f0_boundary() -> None:
    at_boundary = analyzer_module._build_measurement_warnings(
        pitch_median_hz=200.0,
        f1_median_hz=400.0,
        has_voice_quality=False,
        sample_rate_hz=44_100,
    )
    above_boundary = analyzer_module._build_measurement_warnings(
        pitch_median_hz=200.1,
        f1_median_hz=400.0,
        has_voice_quality=False,
        sample_rate_hz=44_100,
    )

    assert not any("High F0" in w for w in at_boundary)
    assert any("High F0" in w for w in above_boundary)


def test_build_measurement_warnings_voice_quality_boundary() -> None:
    at_boundary = analyzer_module._build_measurement_warnings(
        pitch_median_hz=175.0,
        f1_median_hz=400.0,
        has_voice_quality=True,
        sample_rate_hz=44_100,
    )
    above_boundary = analyzer_module._build_measurement_warnings(
        pitch_median_hz=175.1,
        f1_median_hz=400.0,
        has_voice_quality=True,
        sample_rate_hz=44_100,
    )

    assert not any("above 175 Hz" in w for w in at_boundary)
    assert any("above 175 Hz" in w for w in above_boundary)


def test_build_measurement_warnings_source_filter_coupling_boundary() -> None:
    # threshold is F0 > 0.8 * F1; with F1=250, boundary is 200.0
    at_boundary = analyzer_module._build_measurement_warnings(
        pitch_median_hz=200.0,
        f1_median_hz=250.0,
        has_voice_quality=False,
        sample_rate_hz=44_100,
    )
    above_boundary = analyzer_module._build_measurement_warnings(
        pitch_median_hz=200.1,
        f1_median_hz=250.0,
        has_voice_quality=False,
        sample_rate_hz=44_100,
    )

    assert not any("source-filter coupling" in w for w in at_boundary)
    assert any("source-filter coupling" in w for w in above_boundary)


def test_build_measurement_warnings_low_sample_rate_boundary() -> None:
    at_boundary = analyzer_module._build_measurement_warnings(
        pitch_median_hz=150.0,
        f1_median_hz=400.0,
        has_voice_quality=False,
        sample_rate_hz=16_000,
    )
    below_boundary = analyzer_module._build_measurement_warnings(
        pitch_median_hz=150.0,
        f1_median_hz=400.0,
        has_voice_quality=False,
        sample_rate_hz=15_999,
    )

    assert not any("16 kHz" in w for w in at_boundary)
    assert any("16 kHz" in w for w in below_boundary)


def test_build_measurement_warnings_low_sr_suppresses_burg_high_f0_warning() -> None:
    """At <16 kHz, formants are skipped, so the Burg resonance caveat is noise."""
    warnings = analyzer_module._build_measurement_warnings(
        pitch_median_hz=220.0,
        f1_median_hz=None,
        has_voice_quality=False,
        sample_rate_hz=12_000,
    )

    assert any("below 16 kHz" in w for w in warnings)
    assert not any("Burg formant accuracy" in w for w in warnings)
    assert not any("source-filter coupling" in w for w in warnings)


def _evidence(
    *,
    pitch_median_hz: float = 150.0,
    f1_median_hz: float | None = 500.0,
    sample_rate_hz: int = 44_100,
    estimated_snr_db: float | None = 40.0,
    has_voice_quality: bool = True,
    has_formant_dispersion: bool = True,
    voice_quality_correction_failed: bool = False,
    voice_quality_ltas_unavailable: bool = False,
    voice_quality_perturbation_unavailable: bool = False,
    clipping_fraction: float = 0.0,
    sibilant_method: str = "energy",
    has_sibilants: bool = False,
    sibilant_segment_count: int | None = None,
    sibilant_result_method: str | None = None,
    sibilant_word_gated_reason: str | None = None,
    coherence: object | None = None,
    has_speaker_similarity: bool = False,
    speaker_similarity_reason: str | None = None,
):
    from vocal_analyzer.models.results import F0TiltCoherence

    if coherence is None:
        coherence = F0TiltCoherence(score=0.8, classification="matched")
    return analyzer_module._build_metric_evidence(
        pitch_median_hz=pitch_median_hz,
        f1_median_hz=f1_median_hz,
        sample_rate_hz=sample_rate_hz,
        estimated_snr_db=estimated_snr_db,
        clipping_fraction=clipping_fraction,
        has_voice_quality=has_voice_quality,
        has_formant_dispersion=has_formant_dispersion,
        voice_quality_correction_failed=voice_quality_correction_failed,
        voice_quality_ltas_unavailable=voice_quality_ltas_unavailable,
        voice_quality_perturbation_unavailable=voice_quality_perturbation_unavailable,
        sibilant_method=sibilant_method,
        has_sibilants=has_sibilants,
        sibilant_segment_count=sibilant_segment_count,
        sibilant_result_method=sibilant_result_method,
        sibilant_word_gated_reason=sibilant_word_gated_reason,
        coherence=coherence,
        has_speaker_similarity=has_speaker_similarity,
        speaker_similarity_reason=speaker_similarity_reason,
    )


def test_build_metric_evidence_clean_recording_is_high_confidence() -> None:
    evidence = _evidence()
    assert evidence["pitch"].confidence == "high"
    assert evidence["resonance"].confidence == "high"
    assert evidence["resonance"].reasons == ()
    assert evidence["voice_quality"].confidence == "high"
    assert evidence["voice_quality"].reasons == ()


def test_build_measurement_warnings_flags_clipping() -> None:
    at_threshold = analyzer_module._build_measurement_warnings(
        pitch_median_hz=150.0,
        f1_median_hz=400.0,
        has_voice_quality=True,
        sample_rate_hz=44_100,
        clipping_fraction=analyzer_module.CLIPPING_WARNING_FRACTION,
    )
    below_threshold = analyzer_module._build_measurement_warnings(
        pitch_median_hz=150.0,
        f1_median_hz=400.0,
        has_voice_quality=True,
        sample_rate_hz=44_100,
        clipping_fraction=analyzer_module.CLIPPING_WARNING_FRACTION - 0.000001,
    )

    assert any("appears clipped" in warning for warning in at_threshold)
    assert not any("appears clipped" in warning for warning in below_threshold)


def test_build_metric_evidence_clipping_downgrades_affected_metrics() -> None:
    evidence = _evidence(
        clipping_fraction=analyzer_module.CLIPPING_WARNING_FRACTION,
        has_sibilants=True,
        sibilant_segment_count=4,
    )

    assert evidence["pitch"].confidence == "high"
    assert evidence["resonance"].confidence == "moderate"
    assert evidence["voice_quality"].confidence == "low"
    assert evidence["sibilants"].confidence == "low"
    assert evidence["resonance"].reasons == ("clipping_detected",)
    assert evidence["voice_quality"].reasons == ("clipping_detected",)
    assert "clipping_detected" in evidence["sibilants"].reasons


def test_build_metric_evidence_low_sample_rate_marks_resonance_unavailable() -> None:
    evidence = _evidence(
        sample_rate_hz=12_000,
        has_voice_quality=False,
        has_formant_dispersion=False,
    )
    assert evidence["resonance"].confidence == "unavailable"
    assert "sample_rate_below_16khz" in evidence["resonance"].reasons
    assert evidence["voice_quality"].confidence == "unavailable"
    assert "sample_rate_below_16khz" in evidence["voice_quality"].reasons


def test_build_metric_evidence_missing_formant_dispersion_is_unavailable() -> None:
    evidence = _evidence(has_formant_dispersion=False)
    assert evidence["resonance"].confidence == "unavailable"
    assert evidence["resonance"].reasons == ("insufficient_usable_formants",)


def test_build_metric_evidence_high_f0_downgrades_resonance_once() -> None:
    evidence = _evidence(pitch_median_hz=220.0, f1_median_hz=600.0)
    assert evidence["resonance"].confidence == "moderate"
    assert evidence["resonance"].reasons == ("high_f0_burg_instability",)


def test_build_metric_evidence_source_filter_coupling_downgrades_resonance() -> None:
    evidence = _evidence(pitch_median_hz=220.0, f1_median_hz=260.0)
    assert "source_filter_coupling" in evidence["resonance"].reasons


def test_build_metric_evidence_low_snr_downgrades_resonance() -> None:
    evidence = _evidence(estimated_snr_db=20.0)
    assert evidence["resonance"].confidence == "moderate"
    assert evidence["resonance"].reasons == ("low_snr",)


def test_build_metric_evidence_all_caveats_push_resonance_to_unavailable() -> None:
    evidence = _evidence(
        pitch_median_hz=220.0,
        f1_median_hz=260.0,
        estimated_snr_db=20.0,
    )
    assert evidence["resonance"].confidence == "unavailable"
    assert set(evidence["resonance"].reasons) == {
        "high_f0_burg_instability",
        "source_filter_coupling",
        "low_snr",
    }


def test_build_metric_evidence_missing_voice_quality_is_unavailable() -> None:
    evidence = _evidence(has_voice_quality=False)
    assert evidence["voice_quality"].confidence == "unavailable"
    assert evidence["voice_quality"].reasons == ("voice_quality_extraction_failed",)


def test_analyze_sound_wires_default_sibilant_extraction(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = {}
    expected = SibilantResult(
        center_of_gravity_hz=7200.0,
        spread_hz=900.0,
        skewness=0.1,
        kurtosis=2.5,
        segment_count=2,
        total_duration_s=0.2,
    )

    def fake_extract(sound, voiced_info):
        captured["sample_rate"] = sound.sampling_frequency
        captured["voiced_count"] = len(voiced_info.voiced_times)
        return expected

    monkeypatch.setattr(analyzer_module, "extract_sibilant_moments", fake_extract)

    result = analyze_sound(sine_200hz)

    assert result.sibilants == expected
    assert captured["voiced_count"] > 0


def test_analyze_sound_skips_sibilants_when_method_off(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def should_not_run(*_args, **_kwargs):
        raise AssertionError("sibilant extraction should be disabled")

    monkeypatch.setattr(analyzer_module, "extract_sibilant_moments", should_not_run)

    result = analyze_sound(sine_200hz, config=AnalysisConfig(sibilant_method="off"))

    assert result.sibilants is None


def test_analyze_sound_word_gated_dispatches_when_transcript_present(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vocal_analyzer.engine.sibilants import WordGatedSibilantOutcome
    from vocal_analyzer.models.transcription import TranscriptSegment

    captured: dict = {}

    def fake_word_gated(sound, voiced_info, word_intervals):
        captured["words"] = [seg.text for seg in word_intervals]
        return WordGatedSibilantOutcome(
            result=SibilantResult(
                center_of_gravity_hz=7200.0,
                spread_hz=900.0,
                skewness=0.1,
                kurtosis=2.5,
                segment_count=4,
                total_duration_s=0.3,
                method="word_gated",
            ),
            reason="ok",
        )

    monkeypatch.setattr(
        analyzer_module,
        "extract_sibilant_moments_word_gated",
        fake_word_gated,
    )

    segments = [
        TranscriptSegment(text="sass", start=0.1, end=0.3),
        TranscriptSegment(text="cat", start=0.4, end=0.6),
    ]
    result = analyze_sound(
        sine_200hz,
        config=AnalysisConfig(sibilant_method="word_gated"),
        transcript_segments=segments,
    )

    assert captured["words"] == ["sass", "cat"]
    assert result.sibilants is not None
    assert result.sibilants.method == "word_gated"
    assert result.metric_evidence["sibilants"].confidence == "high"
    assert result.metric_evidence["sibilants"].reasons == ("word_gated",)


def test_analyze_sound_word_gated_without_transcript_is_unavailable(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def should_not_run(*_args, **_kwargs):
        raise AssertionError("word-gated extractor should not run without transcript")

    monkeypatch.setattr(
        analyzer_module,
        "extract_sibilant_moments_word_gated",
        should_not_run,
    )

    result = analyze_sound(
        sine_200hz,
        config=AnalysisConfig(sibilant_method="word_gated"),
    )

    assert result.sibilants is None
    assert result.metric_evidence["sibilants"].confidence == "unavailable"
    assert result.metric_evidence["sibilants"].reasons == ("transcript_unavailable",)


def test_analyze_sound_skips_sibilants_below_sample_rate_guard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sample_rate = 12_000
    t = np.arange(sample_rate * 2) / sample_rate
    sound = parselmouth.Sound(
        0.2 * np.sin(2 * np.pi * 200 * t),
        sampling_frequency=sample_rate,
    )

    def should_not_run(*_args, **_kwargs):
        raise AssertionError("low sample rate should skip sibilant extraction")

    monkeypatch.setattr(analyzer_module, "extract_sibilant_moments", should_not_run)

    result = analyze_sound(sound, config=AnalysisConfig(preprocess=False))

    assert result.sibilants is None


def test_build_metric_evidence_sibilants_unavailable_below_sample_rate() -> None:
    evidence = _evidence(sample_rate_hz=12_000, has_sibilants=False)

    assert evidence["sibilants"].confidence == "unavailable"
    assert evidence["sibilants"].reasons == ("sample_rate_below_16khz",)


def test_build_metric_evidence_sibilants_unavailable_when_not_detected() -> None:
    evidence = _evidence(has_sibilants=False)

    assert evidence["sibilants"].confidence == "unavailable"
    assert evidence["sibilants"].reasons == ("no_sibilant_detected",)


def test_build_metric_evidence_sibilants_low_confidence_when_low_snr() -> None:
    evidence = _evidence(
        estimated_snr_db=20.0,
        has_sibilants=True,
        sibilant_segment_count=4,
    )

    assert evidence["sibilants"].confidence == "low"
    assert evidence["sibilants"].reasons == ("heuristic_detector", "low_snr")


def test_build_metric_evidence_sibilants_low_confidence_when_low_coverage() -> None:
    evidence = _evidence(has_sibilants=True, sibilant_segment_count=2)

    assert evidence["sibilants"].confidence == "low"
    assert evidence["sibilants"].reasons == (
        "heuristic_detector",
        "sibilant_low_coverage",
    )


def test_build_metric_evidence_sibilants_moderate_for_normal_heuristic() -> None:
    evidence = _evidence(has_sibilants=True, sibilant_segment_count=3)

    assert evidence["sibilants"].confidence == "moderate"
    assert evidence["sibilants"].reasons == ("heuristic_detector",)


def test_build_metric_evidence_sibilants_high_for_word_gated_agreement() -> None:
    evidence = _evidence(
        sibilant_method="word_gated",
        has_sibilants=True,
        sibilant_segment_count=4,
        sibilant_word_gated_reason="ok",
    )

    assert evidence["sibilants"].confidence == "high"
    assert evidence["sibilants"].reasons == ("word_gated",)


def test_build_metric_evidence_sibilants_high_for_phone_gated_agreement() -> None:
    evidence = _evidence(
        sibilant_method="word_gated",
        has_sibilants=True,
        sibilant_segment_count=4,
        sibilant_result_method="phone_gated",
        sibilant_word_gated_reason="ok",
    )

    assert evidence["sibilants"].confidence == "high"
    assert evidence["sibilants"].reasons == ("phone_gated",)


def test_build_metric_evidence_word_gated_low_when_low_snr() -> None:
    evidence = _evidence(
        sibilant_method="word_gated",
        estimated_snr_db=20.0,
        has_sibilants=True,
        sibilant_segment_count=4,
        sibilant_word_gated_reason="ok",
    )

    assert evidence["sibilants"].confidence == "low"
    assert evidence["sibilants"].reasons == ("word_gated", "low_snr")


def test_build_metric_evidence_word_gated_low_when_low_coverage() -> None:
    evidence = _evidence(
        sibilant_method="word_gated",
        has_sibilants=True,
        sibilant_segment_count=2,
        sibilant_word_gated_reason="ok",
    )

    assert evidence["sibilants"].confidence == "low"
    assert evidence["sibilants"].reasons == ("word_gated", "sibilant_low_coverage")


def test_build_metric_evidence_word_gated_flags_missing_transcript() -> None:
    evidence = _evidence(
        sibilant_method="word_gated",
        has_sibilants=False,
        sibilant_word_gated_reason="transcript_unavailable",
    )

    assert evidence["sibilants"].confidence == "unavailable"
    assert evidence["sibilants"].reasons == ("transcript_unavailable",)


def test_build_metric_evidence_word_gated_flags_no_sibilant_words() -> None:
    evidence = _evidence(
        sibilant_method="word_gated",
        has_sibilants=False,
        sibilant_word_gated_reason="no_sibilant_words",
    )

    assert evidence["sibilants"].confidence == "unavailable"
    assert evidence["sibilants"].reasons == ("no_sibilant_words_in_transcript",)


def test_build_metric_evidence_word_gated_flags_no_frames_in_words() -> None:
    """Qualifying words matched, but every frame inside them was rejected.

    Distinct from the energy path's generic ``no_sibilant_detected`` so
    the UI can tell a user that the gate *did* find s/z words — the
    spectral detector just rejected every frame inside them.
    """
    evidence = _evidence(
        sibilant_method="word_gated",
        has_sibilants=False,
        sibilant_word_gated_reason="no_frames_detected",
    )

    assert evidence["sibilants"].confidence == "unavailable"
    assert evidence["sibilants"].reasons == ("no_sibilant_frames_in_words",)


def test_build_metric_evidence_phone_gated_flags_no_sibilant_phones() -> None:
    evidence = _evidence(
        sibilant_method="word_gated",
        has_sibilants=False,
        sibilant_word_gated_reason="no_sibilant_phones",
    )

    assert evidence["sibilants"].confidence == "unavailable"
    assert evidence["sibilants"].reasons == ("no_sibilant_phones_in_alignment",)


def test_build_metric_evidence_phone_gated_flags_no_frames_in_phones() -> None:
    evidence = _evidence(
        sibilant_method="word_gated",
        has_sibilants=False,
        sibilant_word_gated_reason="no_sibilant_frames_in_phones",
    )

    assert evidence["sibilants"].confidence == "unavailable"
    assert evidence["sibilants"].reasons == ("no_sibilant_frames_in_phones",)


def test_build_metric_evidence_voice_quality_flags_high_f0_and_low_snr() -> None:
    evidence = _evidence(pitch_median_hz=360.0, estimated_snr_db=20.0)
    assert evidence["voice_quality"].confidence == "low"
    assert "high_f0_suppression" in evidence["voice_quality"].reasons
    assert "low_snr" in evidence["voice_quality"].reasons


def test_build_metric_evidence_voice_quality_flags_correction_failed() -> None:
    evidence = _evidence(voice_quality_correction_failed=True)
    assert evidence["voice_quality"].confidence == "low"
    assert evidence["voice_quality"].reasons == ("correction_failed",)


# ── Threshold-boundary pins ────────────────────────────────────────────
#
# The policy in ``_build_metric_evidence`` uses strict ``>`` comparators
# at several thresholds. A future refactor that flips them to ``>=``
# would silently shift the confidence string for every recording that
# happens to land exactly on the boundary. The tests below pin the
# at-vs-just-above behavior for each threshold so that class of
# regression fails in pytest rather than only in a baseline re-bless.


def test_build_metric_evidence_pitch_200_boundary_is_high() -> None:
    at_boundary = _evidence(pitch_median_hz=200.0)
    just_above = _evidence(pitch_median_hz=200.1)
    assert at_boundary["resonance"].confidence == "high"
    assert just_above["resonance"].confidence == "moderate"
    assert "high_f0_burg_instability" in just_above["resonance"].reasons


def test_build_metric_evidence_snr_30_boundary_is_high() -> None:
    at_boundary = _evidence(estimated_snr_db=30.0)
    just_below = _evidence(estimated_snr_db=29.9)
    assert at_boundary["resonance"].confidence == "high"
    assert "low_snr" not in at_boundary["resonance"].reasons
    assert just_below["resonance"].confidence == "moderate"
    assert "low_snr" in just_below["resonance"].reasons


def test_build_metric_evidence_voice_quality_f0_175_boundary_is_high() -> None:
    at_boundary = _evidence(pitch_median_hz=175.0)
    just_above = _evidence(pitch_median_hz=175.1)
    assert at_boundary["voice_quality"].confidence == "high"
    assert "high_f0_suppression" not in at_boundary["voice_quality"].reasons
    assert just_above["voice_quality"].confidence == "low"
    assert "high_f0_suppression" in just_above["voice_quality"].reasons


def test_build_metric_evidence_sample_rate_16khz_boundary() -> None:
    at_boundary = _evidence(sample_rate_hz=16_000)
    below_boundary = _evidence(
        sample_rate_hz=15_999,
        has_voice_quality=False,
        has_formant_dispersion=False,
    )
    assert at_boundary["resonance"].confidence == "high"
    assert below_boundary["resonance"].confidence == "unavailable"
    assert "sample_rate_below_16khz" in below_boundary["resonance"].reasons


def test_downgrade_clamps_at_unavailable() -> None:
    # Cheap insurance: the ``max(0, idx - 1)`` clamp is currently
    # unreachable through the _build_metric_evidence control flow
    # (every branch that calls _downgrade starts at 'high'), but pin
    # the clamp directly so a future caller that starts from 'low' or
    # 'unavailable' doesn't silently wrap or raise.
    assert analyzer_module._downgrade("unavailable") == "unavailable"
    assert analyzer_module._downgrade("low") == "unavailable"
    assert analyzer_module._downgrade("moderate") == "low"
    assert analyzer_module._downgrade("high") == "moderate"


def test_analyze_sound_populates_metric_evidence(default_sine_result) -> None:
    result = default_sine_result
    assert set(result.metric_evidence.keys()) >= {"pitch", "resonance", "voice_quality"}
    assert result.metric_evidence["pitch"].confidence == "high"


def test_build_measurement_warnings_low_sr_suppresses_source_filter_even_with_f1() -> None:
    """Low-SR gate must not rely on f1_median_hz being None.

    The analyzer currently nulls f1_median_hz when it skips the formant
    pipeline at low SR, so the implicit ``f1_median_hz is None`` branch
    happens to suppress this warning. Pin the explicit ``not low_sample_rate``
    gate so a future change that back-fills f1_median_hz at low SR cannot
    silently re-activate a warning about resonance that was never measured.
    """
    warnings = analyzer_module._build_measurement_warnings(
        pitch_median_hz=500.0,  # normally triggers F0 > 0.8 * F1 at F1=600
        f1_median_hz=600.0,
        has_voice_quality=False,
        sample_rate_hz=12_000,
    )

    assert not any("source-filter coupling" in w for w in warnings)


def _stub_workspace_pitch(
    monkeypatch: pytest.MonkeyPatch,
    pitch_result: PitchResult,
) -> None:
    voiced_info = VoicedFrameInfo(
        voiced_times=np.array([0.1, 0.2, 0.3]),
        voiced_mask=np.array([True, True, True]),
        total_frames=3,
    )
    pitch_frame_track = PitchFrameTrack(
        frequencies_hz=np.array([pitch_result.min, pitch_result.median, pitch_result.max]),
        times_s=voiced_info.voiced_times,
        effective_floor_hz=75.0,
        effective_ceiling_hz=600.0,
    )
    monkeypatch.setattr(
        analyzer_module,
        "extract_pitch_frame_track",
        lambda *_args, **_kwargs: pitch_frame_track,
    )
    monkeypatch.setattr(
        analyzer_module,
        "summarize_pitch_frame_track",
        lambda _track: (pitch_result, voiced_info),
    )


def test_analyze_sound_adds_expected_measurement_warnings(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        analyzer_module,
        "validate_audio",
        lambda sound, path: AudioInfo(
            duration_seconds=sound.duration,
            sample_rate=44_100,
            num_channels=1,
            file_path=str(path),
        ),
    )
    _stub_workspace_pitch(
        monkeypatch,
        PitchResult(
            mean=210.0,
            median=210.0,
            min=200.0,
            max=220.0,
            std_dev=5.0,
            range=20.0,
            percentage_voiced=0.9,
        ),
    )
    monkeypatch.setattr(
        analyzer_module,
        "prepare_formant_analysis",
        lambda *_args, **_kwargs: SimpleNamespace(
            formant=object(),
            formant_ceiling_hz=5500.0,
        ),
    )
    monkeypatch.setattr(
        analyzer_module,
        "extract_formants",
        lambda *_args, **_kwargs: FormantResult(
            whole_recording=WholeRecordingFormantAnalysis(
                f1_median=240.0,
                f2_median=1800.0,
                f3_median=3000.0,
                num_voiced_frames=3,
            )
        ),
    )
    monkeypatch.setattr(
        analyzer_module,
        "extract_hnr",
        lambda *_args, **_kwargs: HarmonicityResult(mean_hnr_db=20.0),
    )
    monkeypatch.setattr(
        analyzer_module,
        "extract_intensity",
        lambda *_args, **_kwargs: IntensityResult(mean_db=70.0),
    )
    monkeypatch.setattr(
        analyzer_module,
        "extract_corrected_voice_quality",
        lambda *_args, **_kwargs: VoiceQualityResult(
            raw_h1_h2_db=4.0,
            corrected_h1_h2_db=3.5,
            preferred_metric="corrected_h1_h2",
        ),
    )

    result = analyze_sound(sine_200hz, file_path="test.wav")

    warnings = result.measurement_warnings
    # One warning per triggered condition (analyzer.py:222-240): F0 > 200 Hz
    # Burg caution, F0 > 175 Hz voice-quality caveat, and F0 close to F1
    # source-filter coupling.
    assert any("High F0" in w for w in warnings)
    assert any("above 175 Hz" in w for w in warnings)
    assert any("source-filter coupling" in w for w in warnings)


def test_analyze_sound_omits_measurement_warnings_when_thresholds_not_met(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        analyzer_module,
        "validate_audio",
        lambda sound, path: AudioInfo(
            duration_seconds=sound.duration,
            sample_rate=44_100,
            num_channels=1,
            file_path=str(path),
        ),
    )
    _stub_workspace_pitch(
        monkeypatch,
        PitchResult(
            mean=150.0,
            median=150.0,
            min=145.0,
            max=155.0,
            std_dev=3.0,
            range=10.0,
            percentage_voiced=0.9,
        ),
    )
    monkeypatch.setattr(
        analyzer_module,
        "prepare_formant_analysis",
        lambda *_args, **_kwargs: SimpleNamespace(
            formant=object(),
            formant_ceiling_hz=5500.0,
        ),
    )
    monkeypatch.setattr(
        analyzer_module,
        "extract_formants",
        lambda *_args, **_kwargs: FormantResult(
            whole_recording=WholeRecordingFormantAnalysis(
                f1_median=400.0,
                f2_median=1600.0,
                f3_median=2600.0,
                num_voiced_frames=3,
            )
        ),
    )
    monkeypatch.setattr(
        analyzer_module,
        "extract_hnr",
        lambda *_args, **_kwargs: HarmonicityResult(mean_hnr_db=20.0),
    )
    monkeypatch.setattr(
        analyzer_module,
        "extract_intensity",
        lambda *_args, **_kwargs: IntensityResult(mean_db=70.0),
    )
    monkeypatch.setattr(
        analyzer_module,
        "extract_corrected_voice_quality",
        lambda *_args, **_kwargs: VoiceQualityResult(
            raw_h1_h2_db=4.0,
            preferred_metric="raw_h1_h2",
        ),
    )

    result = analyze_sound(sine_200hz, file_path="test.wav")

    assert result.measurement_warnings == []


def test_analyze_sound_warns_on_voice_quality_and_intensity_failure(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        analyzer_module,
        "validate_audio",
        lambda sound, path: AudioInfo(
            duration_seconds=sound.duration,
            sample_rate=44_100,
            num_channels=1,
            file_path=str(path),
        ),
    )
    _stub_workspace_pitch(
        monkeypatch,
        PitchResult(
            mean=150.0,
            median=150.0,
            min=145.0,
            max=155.0,
            std_dev=3.0,
            range=10.0,
            percentage_voiced=0.9,
        ),
    )
    monkeypatch.setattr(
        analyzer_module,
        "prepare_formant_analysis",
        lambda *_args, **_kwargs: SimpleNamespace(
            formant=object(),
            formant_ceiling_hz=5500.0,
        ),
    )
    monkeypatch.setattr(
        analyzer_module,
        "extract_formants",
        lambda *_args, **_kwargs: FormantResult(
            whole_recording=WholeRecordingFormantAnalysis(
                f1_median=400.0,
                f2_median=1600.0,
                f3_median=2600.0,
                num_voiced_frames=3,
            )
        ),
    )
    monkeypatch.setattr(
        analyzer_module,
        "extract_hnr",
        lambda *_args, **_kwargs: HarmonicityResult(mean_hnr_db=20.0),
    )
    monkeypatch.setattr(
        analyzer_module,
        "extract_intensity",
        lambda *_args, **_kwargs: IntensityResult(mean_db=None),
    )
    monkeypatch.setattr(
        analyzer_module,
        "extract_corrected_voice_quality",
        lambda *_args, **_kwargs: None,
    )

    result = analyze_sound(sine_200hz, file_path="test.wav")

    assert any("Harmonic voice-quality extraction" in w for w in result.measurement_warnings)
    assert any("Intensity measurement" in w for w in result.measurement_warnings)


def test_analyze_sound_emits_snr_warning_below_threshold(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Per #74: when the SNR estimator returns a value below the
    Bridge2AI 30 dB threshold, the analyzer surfaces a noisy-recording
    warning that ranks measurement robustness explicitly — pitch most
    robust, whole-recording formant / resonance estimates cautionary,
    voice-quality and HNR the most likely to be biased."""
    monkeypatch.setattr(
        analyzer_module,
        "validate_audio",
        lambda sound, path: AudioInfo(
            duration_seconds=sound.duration,
            sample_rate=44_100,
            num_channels=1,
            file_path=str(path),
        ),
    )
    monkeypatch.setattr(
        analyzer_module,
        "estimate_snr_db",
        lambda _sound, _voiced_times: 18.5,  # well under SNR_WARNING_THRESHOLD_DB
    )
    _stub_workspace_pitch(
        monkeypatch,
        PitchResult(
            mean=150.0,
            median=150.0,
            min=145.0,
            max=155.0,
            std_dev=3.0,
            range=10.0,
            percentage_voiced=0.9,
        ),
    )
    monkeypatch.setattr(
        analyzer_module,
        "prepare_formant_analysis",
        lambda *_args, **_kwargs: SimpleNamespace(
            formant=object(),
            formant_ceiling_hz=5500.0,
        ),
    )
    monkeypatch.setattr(
        analyzer_module,
        "extract_formants",
        lambda *_args, **_kwargs: FormantResult(
            whole_recording=WholeRecordingFormantAnalysis(
                f1_median=400.0,
                f2_median=1600.0,
                f3_median=2600.0,
                num_voiced_frames=3,
            )
        ),
    )
    monkeypatch.setattr(
        analyzer_module,
        "extract_hnr",
        lambda *_args, **_kwargs: HarmonicityResult(mean_hnr_db=20.0),
    )
    monkeypatch.setattr(
        analyzer_module,
        "extract_intensity",
        lambda *_args, **_kwargs: IntensityResult(mean_db=70.0),
    )
    monkeypatch.setattr(
        analyzer_module,
        "extract_corrected_voice_quality",
        lambda *_args, **_kwargs: VoiceQualityResult(
            raw_h1_h2_db=4.0,
            preferred_metric="raw_h1_h2",
        ),
    )

    result = analyze_sound(sine_200hz, file_path="test.wav")

    snr_warnings = [w for w in result.measurement_warnings if "noisy" in w.lower()]
    assert len(snr_warnings) == 1
    snr_warning = snr_warnings[0]
    assert "18 dB" in snr_warning or "19 dB" in snr_warning
    # The warning must rank measurement robustness, per the audit
    # guidance: pitch most robust, resonance cautionary, voice-quality
    # and HNR most biased.
    lowered = snr_warning.lower()
    assert "pitch" in lowered
    assert "most robust" in lowered
    assert "resonance" in lowered
    assert "added caution" in lowered
    assert "voice-quality" in lowered
    assert "hnr" in lowered
    assert result.audio_info.estimated_snr_db == 18.5


def test_custom_config(sine_200hz: parselmouth.Sound):
    config = AnalysisConfig(pitch_floor=100.0, pitch_ceiling=400.0)
    result = analyze_sound(sine_200hz, config=config, file_path="test.wav")
    assert result.pitch.median > 0


def test_analysis_config_default_goal_profile_is_feminine_reference() -> None:
    config = AnalysisConfig()
    assert config.goal_profile == "feminine_reference"


def test_analysis_config_rejects_unknown_goal_profile() -> None:
    with pytest.raises(ValueError, match="Unknown voice goal profile 'bogus'"):
        AnalysisConfig(goal_profile="bogus")


def test_analyze_sound_propagates_goal_profile_to_result(
    sine_200hz: parselmouth.Sound,
) -> None:
    config = AnalysisConfig(goal_profile="masculine_reference")
    result = analyze_sound(sine_200hz, config=config, file_path="test.wav")
    assert result.goal_profile == "masculine_reference"


def test_analyze_sound_populates_f0_tilt_coherence_when_voice_quality_present(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """End-to-end: analyze_sound should compute and attach F0/tilt coherence
    when voice_quality has a usable tilt value."""
    monkeypatch.setattr(
        analyzer_module,
        "extract_corrected_voice_quality",
        lambda *_args, **_kwargs: VoiceQualityResult(
            raw_h1_h2_db=4.0,
            corrected_h1_h2_db=4.0,
            preferred_metric="corrected_h1_h2",
        ),
    )
    result = analyze_sound(sine_200hz, file_path="test.wav")
    assert result.f0_tilt_coherence is not None
    assert 0.0 <= result.f0_tilt_coherence.score <= 1.0


def test_analyze_sound_omits_f0_tilt_coherence_when_voice_quality_unusable(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When voice quality returns no tilt fields, coherence is not attached."""
    monkeypatch.setattr(
        analyzer_module,
        "extract_corrected_voice_quality",
        lambda *_args, **_kwargs: VoiceQualityResult(
            raw_h1_h2_db=None,
            corrected_h1_h2_db=None,
        ),
    )
    result = analyze_sound(sine_200hz, file_path="test.wav")
    assert result.f0_tilt_coherence is None


def test_analyze_sound_populates_ltas_measures_on_healthy_input(default_sine_result) -> None:
    """End-to-end: real LTAS extraction fills the three new fields."""
    result = default_sine_result
    assert result.voice_quality is not None
    assert result.voice_quality.alpha_ratio_db is not None
    assert result.voice_quality.hammarberg_index_db is not None
    assert result.voice_quality.spectral_slope_db_per_oct is not None


def test_analyze_sound_leaves_ltas_fields_none_when_helper_returns_none(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If extract_ltas_measures fails, voice_quality keeps the LTAS fields
    as None and the rest of the result is unaffected."""
    monkeypatch.setattr(analyzer_module, "extract_ltas_measures", lambda *_args, **_kwargs: None)
    result = analyze_sound(sine_200hz, file_path="test.wav")
    assert result.voice_quality is not None
    assert result.voice_quality.alpha_ratio_db is None
    assert result.voice_quality.hammarberg_index_db is None
    assert result.voice_quality.spectral_slope_db_per_oct is None
    # Other voice_quality fields still populated.
    assert result.voice_quality.raw_h1_h2_db is not None or (
        result.voice_quality.corrected_h1_h2_db is not None
    )


def test_analyze_sound_populates_perturbation_measures_on_healthy_input(
    default_sine_result,
) -> None:
    result = default_sine_result

    assert result.voice_quality is not None
    assert result.voice_quality.jitter_local_percent is not None
    assert result.voice_quality.shimmer_local_percent is not None


def test_analyze_sound_marks_perturbation_unavailable_when_helper_returns_none(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        analyzer_module, "extract_perturbation_measures", lambda *_args, **_kwargs: None
    )
    result = analyze_sound(sine_200hz, file_path="test.wav")

    assert result.voice_quality is not None
    assert result.voice_quality.jitter_local_percent is None
    assert result.voice_quality.shimmer_local_percent is None
    assert "perturbation_unavailable" in result.metric_evidence["voice_quality"].reasons


def test_analyze_sound_omits_perturbation_reason_when_partial_value_exists(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vocal_analyzer.engine.voice_quality import PerturbationMeasures

    monkeypatch.setattr(
        analyzer_module,
        "extract_perturbation_measures",
        lambda *_args, **_kwargs: PerturbationMeasures(
            jitter_local_percent=0.42,
            shimmer_local_percent=None,
        ),
    )
    result = analyze_sound(sine_200hz, file_path="test.wav")

    assert result.voice_quality is not None
    assert result.voice_quality.jitter_local_percent == 0.42
    assert result.voice_quality.shimmer_local_percent is None
    assert "perturbation_unavailable" not in result.metric_evidence["voice_quality"].reasons


def test_metric_evidence_includes_f0_tilt_coherence_high_when_inputs_clean() -> None:
    evidence = _evidence()
    assert "f0_tilt_coherence" in evidence
    assert evidence["f0_tilt_coherence"].confidence == "high"
    assert evidence["f0_tilt_coherence"].reasons == ()


def test_metric_evidence_f0_tilt_coherence_inherits_worse_pitch_or_voice_quality() -> None:
    """Confidence should track the lower of pitch / voice_quality."""
    evidence = _evidence(estimated_snr_db=10.0)  # low_snr drops voice_quality + resonance
    assert evidence["voice_quality"].confidence == "low"
    assert evidence["f0_tilt_coherence"].confidence == "low"
    assert "low_snr" in evidence["f0_tilt_coherence"].reasons


def test_metric_evidence_f0_tilt_coherence_unavailable_when_input_missing() -> None:
    """When the coherence helper returned None, evidence reports
    unavailable / insufficient_data."""
    evidence = analyzer_module._build_metric_evidence(
        pitch_median_hz=150.0,
        f1_median_hz=500.0,
        sample_rate_hz=44_100,
        estimated_snr_db=40.0,
        has_voice_quality=True,
        has_formant_dispersion=True,
        voice_quality_correction_failed=False,
        coherence=None,
    )
    assert evidence["f0_tilt_coherence"].confidence == "unavailable"
    assert evidence["f0_tilt_coherence"].reasons == ("insufficient_data",)


def test_metric_evidence_f0_tilt_coherence_merges_upstream_reasons_when_unavailable() -> None:
    """When coherence is None but voice_quality already flagged caveats,
    the coherence record should cite them so the UI can show a real
    cause instead of a bare 'insufficient_data'."""
    evidence = analyzer_module._build_metric_evidence(
        pitch_median_hz=180.0,  # high_f0_suppression
        f1_median_hz=500.0,
        sample_rate_hz=44_100,
        estimated_snr_db=10.0,  # low_snr
        has_voice_quality=True,
        has_formant_dispersion=True,
        voice_quality_correction_failed=False,
        coherence=None,
    )
    reasons = evidence["f0_tilt_coherence"].reasons
    assert reasons[0] == "insufficient_data"
    assert "high_f0_suppression" in reasons
    assert "low_snr" in reasons


def test_metric_evidence_f0_tilt_coherence_unions_pitch_and_voice_quality_reasons() -> None:
    """When both metric inputs flag distinct caveats, coherence carries both."""
    evidence = _evidence(
        pitch_median_hz=180.0,  # > HIGH_F0_SUPPRESSION_HZ (175)
        estimated_snr_db=10.0,  # low_snr triggers
    )
    coherence_reasons = evidence["f0_tilt_coherence"].reasons
    # Pitch evidence is currently always "high" with no reasons; voice_quality
    # contributes both. The union dedupes preserving order.
    assert "high_f0_suppression" in coherence_reasons
    assert "low_snr" in coherence_reasons


def test_metric_evidence_voice_quality_omits_ltas_unavailable_when_populated() -> None:
    """LTAS populated → no ltas_unavailable reason; confidence stays 'high'."""
    evidence = _evidence()
    assert "ltas_unavailable" not in evidence["voice_quality"].reasons
    assert evidence["voice_quality"].confidence == "high"


def test_metric_evidence_voice_quality_carries_ltas_unavailable_without_degrading() -> None:
    """LTAS missing while H1-H2 / CPPS healthy → reason is recorded but
    confidence ladder is unchanged. LTAS is a complement, not a gate."""
    evidence = _evidence(voice_quality_ltas_unavailable=True)
    assert "ltas_unavailable" in evidence["voice_quality"].reasons
    assert evidence["voice_quality"].confidence == "high"


def test_metric_evidence_coherence_inherits_ltas_unavailable() -> None:
    """When coherence is computed, its reason union picks up the new token."""
    evidence = _evidence(voice_quality_ltas_unavailable=True)
    assert "ltas_unavailable" in evidence["f0_tilt_coherence"].reasons


def test_metric_evidence_voice_quality_carries_perturbation_unavailable_without_degrading() -> None:
    """Missing jitter/shimmer records a reason while keeping confidence high."""
    evidence = _evidence(voice_quality_perturbation_unavailable=True)
    assert "perturbation_unavailable" in evidence["voice_quality"].reasons
    assert evidence["voice_quality"].confidence == "high"


def test_metric_evidence_coherence_inherits_perturbation_unavailable() -> None:
    evidence = _evidence(voice_quality_perturbation_unavailable=True)
    assert "perturbation_unavailable" in evidence["f0_tilt_coherence"].reasons


def test_metric_evidence_does_not_emit_ltas_unavailable_when_voice_quality_missing() -> None:
    """The ltas_unavailable reason only fires inside the voice_quality
    populated branch — when voice_quality is None, the reason must not
    appear (the structural guard at the call site enforces this; lock
    the contract here so a refactor can't move the append outside)."""
    evidence = _evidence(has_voice_quality=False, voice_quality_ltas_unavailable=True)
    assert "ltas_unavailable" not in evidence["voice_quality"].reasons


def test_metric_evidence_skips_perturbation_reason_when_vq_missing() -> None:
    evidence = _evidence(has_voice_quality=False, voice_quality_perturbation_unavailable=True)
    assert "perturbation_unavailable" not in evidence["voice_quality"].reasons


def test_analyze_sound_omits_ltas_unavailable_when_partial_ltas_populated(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When LTAS extraction yields a slope but no alpha/Hammarberg
    (e.g., sample-rate-driven Nyquist clipping in the band helpers),
    the orchestrator must NOT add ltas_unavailable. The token only
    fires when all three fields end up None."""
    from vocal_analyzer.engine.voice_quality import LtasMeasures

    monkeypatch.setattr(
        analyzer_module,
        "extract_ltas_measures",
        lambda *_args, **_kwargs: LtasMeasures(
            alpha_ratio_db=None,
            hammarberg_index_db=None,
            spectral_slope_db_per_oct=-7.3,
        ),
    )
    result = analyze_sound(sine_200hz, file_path="test.wav")
    assert result.voice_quality is not None
    assert result.voice_quality.spectral_slope_db_per_oct == -7.3
    assert "ltas_unavailable" not in result.metric_evidence["voice_quality"].reasons


def test_analyze_sound_propagates_spectral_tilt(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        analyzer_module,
        "extract_corrected_voice_quality",
        lambda *_args, **_kwargs: VoiceQualityResult(
            raw_h1_h2_db=4.2,
            corrected_h1_h2_db=3.1,
            preferred_metric="corrected_h1_h2",
        ),
    )

    result = analyze_sound(sine_200hz, file_path="test.wav")

    assert result.spectral_tilt == 4.2
    assert result.voice_quality is not None
    assert result.voice_quality.corrected_h1_h2_db == 3.1


def test_analyze_sound_tolerates_missing_spectral_tilt(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        analyzer_module,
        "extract_corrected_voice_quality",
        lambda *_args, **_kwargs: None,
    )

    result = analyze_sound(sine_200hz, file_path="test.wav")

    assert result.spectral_tilt is None
    assert result.voice_quality is not None
    assert result.voice_quality.preferred_value() is None


def test_analyze_sound_nulls_spectral_tilt_when_raw_h1_h2_suppressed(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Legacy spectral_tilt must not leak the suppressed raw H1-H2 value."""
    monkeypatch.setattr(
        analyzer_module,
        "extract_corrected_voice_quality",
        lambda *_args, **_kwargs: VoiceQualityResult(
            raw_h1_h2_db=5.2,
            raw_h1_h2_suppressed_at_high_f0=True,
        ),
    )

    result = analyze_sound(sine_200hz, file_path="test.wav")

    assert result.voice_quality is not None
    assert result.voice_quality.raw_h1_h2_db == 5.2
    assert result.voice_quality.raw_h1_h2_suppressed_at_high_f0 is True
    assert result.spectral_tilt is None


def test_analyze_sound_skips_resonance_and_harmonics_below_16khz(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sample rates below 16 kHz skip formants and harmonics, but not complements."""
    monkeypatch.setattr(
        analyzer_module,
        "validate_audio",
        lambda sound, path: AudioInfo(
            duration_seconds=sound.duration,
            sample_rate=12_000,
            num_channels=1,
            file_path=str(path),
        ),
    )
    sentinel: dict[str, bool] = {"formant_called": False, "voice_quality_called": False}

    def _fail_formant(*_args, **_kwargs):
        sentinel["formant_called"] = True
        raise AssertionError("extract_formants must not be called below 16 kHz")

    def _fail_voice_quality(*_args, **_kwargs):
        sentinel["voice_quality_called"] = True
        raise AssertionError("extract_corrected_voice_quality must not be called below 16 kHz")

    monkeypatch.setattr(analyzer_module, "extract_formants", _fail_formant)
    monkeypatch.setattr(analyzer_module, "extract_corrected_voice_quality", _fail_voice_quality)

    result = analyze_sound(sine_200hz, file_path="lowfs.wav")

    assert sentinel == {"formant_called": False, "voice_quality_called": False}
    assert result.formants.whole_recording is None
    assert result.formants.per_vowel is None
    assert result.voice_quality is not None
    assert result.voice_quality.preferred_value() is None
    assert result.voice_quality.correction_failed is False
    assert result.spectral_tilt is None
    assert result.pitch.median > 0  # pitch still computed
    assert any("below 16 kHz" in w for w in result.measurement_warnings)
    # The generic "Voice-quality extraction was unsuccessful" message must
    # not double-fire when the actual reason is the sample-rate gate.
    assert not any(
        "Voice-quality extraction was unsuccessful" in w for w in result.measurement_warnings
    )


def test_analyze_sound_rejects_short_audio(short_sine: parselmouth.Sound):
    with pytest.raises(AudioTooShortError, match="too short to analyze"):
        analyze_sound(short_sine, file_path="short.wav")


def test_analyze_sound_rejects_silence(silence: parselmouth.Sound):
    with pytest.raises(UnusableAudioError, match="no voiced audio"):
        analyze_sound(silence, file_path="silence.wav")


def test_analyze_sound_rejects_constant_unvoiced_audio():
    sound = parselmouth.Sound(np.ones(44_100 * 2) * 0.1, sampling_frequency=44_100)

    with pytest.raises(UnusableAudioError, match="no voiced audio"):
        analyze_sound(sound, file_path="constant.wav")


def test_analyze_sound_rejects_empty_audio():
    sound = parselmouth.Sound(np.array([]), sampling_frequency=44_100)

    with pytest.raises(UnusableAudioError, match="empty"):
        analyze_sound(sound, file_path="empty.wav")


def test_analyze_sound_rejects_non_finite_audio():
    sound = parselmouth.Sound(np.full(44_100, np.nan), sampling_frequency=44_100)

    with pytest.raises(UnusableAudioError, match="non-finite"):
        analyze_sound(sound, file_path="nan.wav")


def _write_wav(path: Path, samples: np.ndarray, *, sample_rate: int = 44_100) -> None:
    sound = parselmouth.Sound(samples, sampling_frequency=sample_rate)
    sound.save(str(path), parselmouth.SoundFileFormat.WAV)


def test_adaptive_pitch_floor_propagates_to_hnr(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Adaptive floor should be passed to HNR extraction, not config defaults."""
    captured: dict[str, float] = {}
    original_extract_hnr = analyzer_module.extract_hnr

    def spy_extract_hnr(sound, min_pitch=75.0):
        captured["min_pitch"] = min_pitch
        return original_extract_hnr(sound, min_pitch=min_pitch)

    monkeypatch.setattr(analyzer_module, "extract_hnr", spy_extract_hnr)

    result = analyze_sound(sine_200hz, file_path="test.wav")

    assert "min_pitch" in captured
    assert result.pitch.effective_floor_hz is not None
    assert captured["min_pitch"] == result.pitch.effective_floor_hz


def test_adaptive_pitch_disabled_via_config(
    sine_200hz: parselmouth.Sound,
) -> None:
    config = AnalysisConfig(adaptive_pitch=False)
    result = analyze_sound(sine_200hz, config=config, file_path="test.wav")
    assert result.pitch.effective_floor_hz == 75.0
    assert result.pitch.effective_ceiling_hz == 600.0


def test_analyze_file_downmixes_stereo_without_changing_results(tmp_path: Path) -> None:
    sample_rate = 44_100
    duration = 3.0
    amplitude = 0.2
    t = np.linspace(0, duration, int(sample_rate * duration), endpoint=False)
    mono_samples = amplitude * np.sin(2 * np.pi * 200 * t)
    stereo_samples = np.vstack([mono_samples, mono_samples])

    mono_path = tmp_path / "mono.wav"
    stereo_path = tmp_path / "stereo.wav"
    _write_wav(mono_path, mono_samples, sample_rate=sample_rate)
    _write_wav(stereo_path, stereo_samples, sample_rate=sample_rate)

    mono_result = analyze_file(mono_path)
    stereo_result = analyze_file(stereo_path)

    assert mono_result.audio_info.num_channels == 1
    assert stereo_result.audio_info.num_channels == 1
    assert stereo_result.audio_info.sample_rate == mono_result.audio_info.sample_rate
    assert stereo_result.audio_info.duration_seconds == pytest.approx(
        mono_result.audio_info.duration_seconds,
        abs=0.01,
    )

    assert stereo_result.pitch.mean == pytest.approx(mono_result.pitch.mean, abs=0.01)
    assert stereo_result.pitch.median == pytest.approx(mono_result.pitch.median, abs=0.01)
    assert stereo_result.pitch.percentage_voiced == pytest.approx(
        mono_result.pitch.percentage_voiced,
        abs=0.001,
    )

    assert mono_result.formants.whole_recording is not None
    assert stereo_result.formants.whole_recording is not None
    assert stereo_result.formants.whole_recording.f1_median == pytest.approx(
        mono_result.formants.whole_recording.f1_median,
        abs=0.01,
    )
    assert stereo_result.formants.whole_recording.f2_median == pytest.approx(
        mono_result.formants.whole_recording.f2_median,
        abs=0.01,
    )
    assert stereo_result.formants.whole_recording.f3_median == pytest.approx(
        mono_result.formants.whole_recording.f3_median,
        abs=0.01,
    )

    assert stereo_result.harmonicity.mean_hnr_db == pytest.approx(
        mono_result.harmonicity.mean_hnr_db,
        abs=0.01,
    )


def test_analyze_sound_preprocesses_by_default(sine_200hz: parselmouth.Sound) -> None:
    assert sine_200hz.sampling_frequency == 44_100
    config = AnalysisConfig()
    result = analyze_sound(sine_200hz, config=config, file_path="test.wav")
    # Preprocessing downsamples to 16 kHz. The audio_info records the
    # original sample rate (from validate_audio before preprocessing).
    assert result.audio_info.sample_rate == 44_100
    # The result should still produce valid pitch data
    assert result.pitch.median > 0


def test_analyze_sound_estimates_clipping_before_preprocess(
    sine_200hz: parselmouth.Sound,
    monkeypatch,
) -> None:
    seen_sample_rates: list[int] = []

    def fake_clipping_fraction(sound: parselmouth.Sound) -> float:
        seen_sample_rates.append(int(sound.sampling_frequency))
        return 0.0

    monkeypatch.setattr(
        analyzer_module,
        "estimate_clipping_fraction",
        fake_clipping_fraction,
    )

    analyze_sound(sine_200hz, file_path="test.wav")

    assert seen_sample_rates == [44_100]


def test_analyze_sound_skips_preprocessing_when_disabled(
    sine_200hz: parselmouth.Sound,
) -> None:
    config = AnalysisConfig(preprocess=False)
    result = analyze_sound(sine_200hz, config=config, file_path="test.wav")
    assert result.audio_info.sample_rate == 44_100
    assert result.pitch.median > 0


# ---------------------------------------------------------------------------
# Speaker-similarity wiring
# ---------------------------------------------------------------------------


def _fake_enrollment(
    *,
    name: str = "my_target",
    model_name: str = "wespeaker_voxceleb_resnet34",
    model_version: str = "LM",
):
    from vocal_analyzer.storage.enrollments import Enrollment

    return Enrollment(
        name=name,
        embedding=(0.6, 0.8) + (0.0,) * 254,
        embedding_model_name=model_name,
        embedding_model_version=model_version,
        source_path="/tmp/x.wav",
        source_sha256="sha",
        created_at="2026-04-18T00:00:00+00:00",
    )


def _wire_similarity_stubs(
    monkeypatch: pytest.MonkeyPatch,
    *,
    runtime_available: bool = True,
    model_exists: bool = True,
    enrollment=None,
    embedding: np.ndarray | None = None,
    embedding_raises: Exception | None = None,
    enrollment_raises: Exception | None = None,
) -> None:
    from vocal_analyzer.storage.enrollments import EnrollmentNotFoundError

    monkeypatch.setattr(
        native_inference.neural,
        "is_available",
        lambda: runtime_available,
    )

    class _FakeModelPath:
        def __init__(self, exists: bool) -> None:
            self._exists = exists

        def exists(self) -> bool:
            return self._exists

    monkeypatch.setattr(
        native_inference,
        "resolve_model_path",
        lambda *_a, **_kw: _FakeModelPath(model_exists),
    )

    if enrollment_raises is not None:

        def raise_enrollment(_name: str):
            raise enrollment_raises

        monkeypatch.setattr(native_inference, "load_enrollment", raise_enrollment)
    else:
        resolved = enrollment or _fake_enrollment()
        monkeypatch.setattr(
            native_inference,
            "load_enrollment",
            lambda _name: resolved,
        )

    if embedding_raises is not None:

        def raise_emb(*_a, **_kw):
            raise embedding_raises

        monkeypatch.setattr(
            native_inference,
            "compute_speaker_embedding",
            raise_emb,
        )
    else:
        vec = (
            embedding
            if embedding is not None
            else np.array(
                [0.6, 0.8] + [0.0] * 254,
                dtype=np.float32,
            )
        )
        monkeypatch.setattr(
            native_inference,
            "compute_speaker_embedding",
            lambda *_a, **_kw: (vec, "wespeaker_voxceleb_resnet34", "LM"),
        )

    # Marker imports to avoid "unused" lints on the error types.
    _ = EnrollmentNotFoundError


def test_analyze_sound_off_skips_speaker_similarity(
    sine_200hz_workspace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def should_not_call(*_a, **_kw):
        raise AssertionError("speaker-similarity pipeline must not run")

    monkeypatch.setattr(
        native_inference,
        "compute_speaker_embedding",
        should_not_call,
    )

    result = analyze_workspace(sine_200hz_workspace, config=AnalysisConfig())

    assert result.speaker_similarity is None


def test_analyze_sound_attaches_speaker_similarity_on_happy_path(
    sine_200hz_workspace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _wire_similarity_stubs(monkeypatch)
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = analyze_workspace(sine_200hz_workspace, config=config)

    assert result.speaker_similarity is not None
    assert result.speaker_similarity.reference_name == "my_target"
    # (0.6, 0.8, 0, ...) dotted with itself normalised = 1.0
    assert result.speaker_similarity.cosine_similarity == pytest.approx(1.0)
    assert result.speaker_similarity.embedding_model_name == ("wespeaker_voxceleb_resnet34")
    assert result.speaker_similarity.embedding_model_version == "LM"


def test_precomputed_embedding_is_reused_for_similarity(
    sine_200hz_workspace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _wire_similarity_stubs(monkeypatch)

    def should_not_infer(*_a, **_kw):
        raise AssertionError("precomputed embedding must avoid duplicate inference")

    monkeypatch.setattr(native_inference, "compute_speaker_embedding", should_not_infer)
    embedding = np.array([0.6, 0.8] + [0.0] * 254, dtype=np.float32)
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = analyze_workspace(
        sine_200hz_workspace,
        config=config,
        speaker_embedding=(embedding, "wespeaker_voxceleb_resnet34", "LM"),
    )

    assert result.speaker_similarity is not None
    assert result.speaker_similarity.cosine_similarity == pytest.approx(1.0)


def test_try_compute_speaker_embedding_is_optional(
    sine_200hz_workspace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(native_inference.neural, "is_available", lambda: False)

    embedding, reason = native_inference.try_compute_speaker_embedding(
        sine_200hz_workspace.sound,
        sine_200hz_workspace.audio_info.sample_rate,
    )

    assert embedding is None
    assert reason == "onnxruntime_not_available"


# ---------------------------------------------------------------------------
# End-to-end gate → evidence-reason coverage.
#
# The gate chain's value is that callers and the UI can trust the
# emitted reason code to match the actual failure. Each test below
# triggers exactly one gate and then pins the evidence reason on the
# final AnalysisResult, not just the nested helper output. A refactor
# that swapped two reason codes would get caught here even if the
# _build_metric_evidence unit tests still passed.
# ---------------------------------------------------------------------------


def _reason_for(result) -> str:
    evidence = result.metric_evidence["speaker_similarity"]
    assert evidence.confidence == "unavailable"
    assert len(evidence.reasons) == 1
    return evidence.reasons[0]


def test_evidence_reason_speaker_similarity_disabled(default_sine_result) -> None:
    assert _reason_for(default_sine_result) == "speaker_similarity_disabled"


def test_evidence_reason_no_reference(
    sine_200hz_workspace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _wire_similarity_stubs(monkeypatch)
    config = AnalysisConfig(speaker_similarity_method="cosine")

    result = analyze_workspace(sine_200hz_workspace, config=config)

    assert _reason_for(result) == "no_reference"


def test_evidence_reason_enrollment_not_found(
    sine_200hz_workspace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vocal_analyzer.storage.enrollments import EnrollmentNotFoundError

    _wire_similarity_stubs(
        monkeypatch,
        enrollment_raises=EnrollmentNotFoundError("ghost"),
    )
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = analyze_workspace(sine_200hz_workspace, config=config)

    assert _reason_for(result) == "enrollment_not_found"


def test_evidence_reason_enrollment_malformed(
    sine_200hz_workspace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _wire_similarity_stubs(
        monkeypatch,
        enrollment_raises=ValueError("bad JSON in enrollment"),
    )
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = analyze_workspace(sine_200hz_workspace, config=config)

    assert _reason_for(result) == "enrollment_malformed"


def test_evidence_reason_sample_rate_below_16khz(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 8 kHz sine — below the neural gate's 16 kHz minimum. The analyzer
    # must skip at the sample-rate gate before it even tries to open
    # the ONNX session.
    sr = 8_000
    t = np.linspace(0, 3.0, sr * 3, endpoint=False)
    low_rate = parselmouth.Sound(np.sin(2 * np.pi * 200 * t), sampling_frequency=sr)

    def should_not_call(*_a, **_kw):
        raise AssertionError("pipeline must not open the session at <16kHz")

    _wire_similarity_stubs(monkeypatch)
    monkeypatch.setattr(
        native_inference,
        "compute_speaker_embedding",
        should_not_call,
    )
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = analyze_sound(low_rate, config=config)

    assert _reason_for(result) == "sample_rate_below_16khz"


def test_evidence_reason_onnxruntime_not_available(
    sine_200hz_workspace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _wire_similarity_stubs(monkeypatch, runtime_available=False)
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = analyze_workspace(sine_200hz_workspace, config=config)

    assert _reason_for(result) == "onnxruntime_not_available"


def test_evidence_reason_model_not_downloaded(
    sine_200hz_workspace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _wire_similarity_stubs(monkeypatch, model_exists=False)
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = analyze_workspace(sine_200hz_workspace, config=config)

    assert _reason_for(result) == "model_not_downloaded"


def test_evidence_reason_embedding_model_mismatch(
    sine_200hz_workspace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _wire_similarity_stubs(
        monkeypatch,
        enrollment=_fake_enrollment(model_name="other", model_version="v1"),
    )
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = analyze_workspace(sine_200hz_workspace, config=config)

    assert _reason_for(result) == "embedding_model_mismatch"


def test_evidence_reason_model_integrity_mismatch(
    sine_200hz_workspace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vocal_analyzer.engine.neural.manifest import ModelIntegrityError

    _wire_similarity_stubs(
        monkeypatch,
        embedding_raises=ModelIntegrityError("sha mismatch"),
    )
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = analyze_workspace(sine_200hz_workspace, config=config)

    assert _reason_for(result) == "model_integrity_mismatch"


def test_evidence_reason_audio_too_short(
    sine_200hz_workspace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vocal_analyzer.engine.neural.speaker_embedding import AudioTooShortError

    _wire_similarity_stubs(
        monkeypatch,
        embedding_raises=AudioTooShortError("too short"),
    )
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = analyze_workspace(sine_200hz_workspace, config=config)

    assert _reason_for(result) == "audio_too_short"


def test_evidence_reason_embedding_unusable(
    sine_200hz_workspace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vocal_analyzer.engine.neural.speaker_embedding import EmbeddingUnusableError

    _wire_similarity_stubs(
        monkeypatch,
        embedding_raises=EmbeddingUnusableError("zero norm"),
    )
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = analyze_workspace(sine_200hz_workspace, config=config)

    assert _reason_for(result) == "embedding_unusable"


def test_evidence_reason_inference_failed(
    sine_200hz_workspace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vocal_analyzer.engine.neural.speaker_embedding import InferenceFailedError

    _wire_similarity_stubs(
        monkeypatch,
        embedding_raises=InferenceFailedError("provider crashed"),
    )
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = analyze_workspace(sine_200hz_workspace, config=config)

    assert _reason_for(result) == "inference_failed"


def test_evidence_reason_happy_path_is_descriptive_cue(
    sine_200hz_workspace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _wire_similarity_stubs(monkeypatch)
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = analyze_workspace(sine_200hz_workspace, config=config)

    evidence = result.metric_evidence["speaker_similarity"]
    assert evidence.confidence == "moderate"
    assert evidence.reasons == ("descriptive_cue",)


def test_evidence_reason_onnxruntime_disappears_mid_run(
    sine_200hz_workspace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # is_available() said yes, but compute_speaker_embedding later
    # raised OnnxRuntimeNotAvailableError (unlikely in practice, but
    # the analyzer has a dedicated branch for it at the session-open
    # site). That branch must still emit onnxruntime_not_available
    # and not let the raise escape.
    _wire_similarity_stubs(
        monkeypatch,
        embedding_raises=native_inference.neural.OnnxRuntimeNotAvailableError(
            "runtime vanished",
        ),
    )
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = analyze_workspace(sine_200hz_workspace, config=config)

    assert _reason_for(result) == "onnxruntime_not_available"


def test_evidence_reason_embedding_unusable_on_dim_mismatch(
    sine_200hz_workspace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Enrollment stores a 256-d vector (the pinned manifest's output
    # dimensionality), but a hand-tampered JSON or an upstream model
    # that silently changed its output dim could produce a different
    # size on the live recording. cosine_similarity then raises
    # ValueError ("shape mismatch"), and the analyzer must route that
    # through the gate chain instead of crashing analyze_sound.
    _wire_similarity_stubs(
        monkeypatch,
        # Live embedding has a different length than the enrollment's 256.
        embedding=np.array([0.6, 0.8, 0.0, 0.0], dtype=np.float32),
    )
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = analyze_workspace(sine_200hz_workspace, config=config)

    assert _reason_for(result) == "embedding_unusable"


def test_evidence_reason_enrollment_malformed_handles_non_dict_json(
    sine_200hz_workspace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A hand-edited enrollment file containing a JSON list or null
    # raises TypeError inside Enrollment.from_dict. The analyzer must
    # catch it as enrollment_malformed rather than propagating.
    _wire_similarity_stubs(
        monkeypatch,
        enrollment_raises=TypeError("'list' object is not subscriptable"),
    )
    config = AnalysisConfig(
        speaker_similarity_method="cosine",
        speaker_reference_name="my_target",
    )

    result = analyze_workspace(sine_200hz_workspace, config=config)

    assert _reason_for(result) == "enrollment_malformed"


# ---------------------------------------------------------------------------
# Speaker-similarity evidence policy
# ---------------------------------------------------------------------------


def test_evidence_speaker_similarity_happy_path_is_moderate() -> None:
    evidence = _evidence(has_speaker_similarity=True)

    assert evidence["speaker_similarity"].confidence == "moderate"
    assert evidence["speaker_similarity"].reasons == ("descriptive_cue",)


def test_evidence_speaker_similarity_never_reaches_high() -> None:
    # Even with ideal upstream conditions (high SNR, no high F0), the
    # speaker-similarity cap remains moderate because the metric is a
    # descriptive cue, not verification.
    evidence = _evidence(
        has_speaker_similarity=True,
        pitch_median_hz=120.0,
        estimated_snr_db=50.0,
    )

    assert evidence["speaker_similarity"].confidence != "high"


@pytest.mark.parametrize(
    "reason",
    [
        "speaker_similarity_disabled",
        "no_reference",
        "enrollment_not_found",
        "enrollment_malformed",
        "sample_rate_below_16khz",
        "onnxruntime_not_available",
        "model_not_downloaded",
        "model_integrity_mismatch",
        "audio_too_short",
        "embedding_unusable",
        "inference_failed",
        "embedding_model_mismatch",
    ],
)
def test_evidence_speaker_similarity_failure_reasons(reason: str) -> None:
    evidence = _evidence(
        has_speaker_similarity=False,
        speaker_similarity_reason=reason,
    )

    assert evidence["speaker_similarity"].confidence == "unavailable"
    assert evidence["speaker_similarity"].reasons == (reason,)


def test_evidence_speaker_similarity_defaults_to_disabled_when_no_reason() -> None:
    # When the analyzer never ran the pipeline at all, the default
    # reason should be the 'off' / disabled token.
    evidence = _evidence(has_speaker_similarity=False)

    assert evidence["speaker_similarity"].confidence == "unavailable"
    assert evidence["speaker_similarity"].reasons == ("speaker_similarity_disabled",)


@pytest.mark.parametrize("median", [0.0, 9_000.0])
def test_complements_survive_invalid_harmonic_pitch(sine_200hz_workspace, median) -> None:
    workspace = replace(
        sine_200hz_workspace,
        pitch_result=replace(sine_200hz_workspace.pitch_result, median=median),
    )
    result = analyze_workspace(workspace)
    quality = result.voice_quality
    assert quality is not None
    assert quality.raw_h1_h2_db is None
    assert quality.corrected_h1_h2_db is None
    assert quality.preferred_value() is None
    for field in (
        "cpps_db",
        "alpha_ratio_db",
        "hammarberg_index_db",
        "spectral_slope_db_per_oct",
        "jitter_local_percent",
        "shimmer_local_percent",
    ):
        assert getattr(quality, field) is not None, field
    assert result.metric_evidence["voice_quality"].confidence == "unavailable"
    assert VoiceQualityResult.from_dict(quality.to_dict()) == quality
    for field in ("center_of_gravity_hz", "spread_hz", "skewness", "kurtosis"):
        assert result.analysis_method_version[field] == ANALYSIS_METHOD_VERSIONS[field]



def test_complements_keep_individual_failures_missing(sine_200hz_workspace, monkeypatch) -> None:
    workspace = replace(
        sine_200hz_workspace,
        pitch_result=replace(sine_200hz_workspace.pitch_result, median=0.0),
        effective_pitch_ceiling_hz=sine_200hz_workspace.effective_pitch_floor_hz,
    )
    monkeypatch.setattr(analyzer_module, "extract_cpps", lambda *_: None)
    result = analyze_workspace(workspace)
    quality = result.voice_quality
    assert quality is not None
    assert quality.cpps_db is None
    assert quality.jitter_local_percent is None
    assert quality.shimmer_local_percent is None
    assert quality.alpha_ratio_db is not None


@pytest.mark.parametrize(
    "field,value",
    [
        ("pitch_floor", 0),
        ("pitch_floor", 39),
        ("pitch_floor", 601),
        ("pitch_ceiling", 99),
        ("pitch_ceiling", 1201),
        ("pitch_floor", float("nan")),
        ("pitch_ceiling", float("inf")),
    ],
)
def test_config_rejects_unsupported_pitch_bounds(field, value):
    with pytest.raises(ValueError, match=field):
        AnalysisConfig(**{field: value})


def test_config_rejects_inverted_pitch_window():
    with pytest.raises(ValueError, match="greater than"):
        AnalysisConfig(pitch_floor=300, pitch_ceiling=300)


def test_completely_unavailable_voice_quality_stays_missing(sine_200hz_workspace, monkeypatch):
    for name in (
        "extract_corrected_voice_quality",
        "extract_cpps",
        "extract_ltas_measures",
        "extract_perturbation_measures",
    ):
        monkeypatch.setattr(analyzer_module, name, lambda *args, **kwargs: None)
    assert analyze_workspace(sine_200hz_workspace).voice_quality is None


def test_unavailable_hnr_survives_all_output_surfaces(sine_200hz, monkeypatch):
    from io import StringIO

    from rich.console import Console

    from vocal_analyzer.cli import display
    from vocal_analyzer.cli.html_report import render_html
    from vocal_analyzer.models.results import AnalysisResult, HarmonicityResult
    from vocal_analyzer.perception.features import export_feature_vector
    from vocal_analyzer.summaries.metric_registry import (
        build_metric_displays,
        metric_display_to_dict,
    )

    monkeypatch.setattr(analyzer_module, "extract_hnr", lambda *a, **k: HarmonicityResult(None))
    result = analyze_sound(
        sine_200hz,
        config=AnalysisConfig(
            adaptive_pitch=False,
            optimize_formant_ceiling=False,
            enable_voice_quality_perception=False,
        ),
    )
    assert result.harmonicity.mean_hnr_db is None
    reasons = ("no_valid_harmonicity_frames",)
    assert result.metric_evidence["harmonicity"].reasons == reasons
    restored = AnalysisResult.from_dict(result.to_dict())
    assert restored.harmonicity.mean_hnr_db is None
    assert restored.metric_evidence["harmonicity"].reasons == reasons
    metric = next(m for m in build_metric_displays(restored) if m.key == "hnr_db")
    payload = metric_display_to_dict(metric)
    assert payload["value"] is None
    assert payload["formatted_value"] == "unavailable"
    assert payload["extras"]["confidence_reasons"] == list(reasons)
    assert "<dt>HNR</dt><dd>unavailable</dd>" in render_html(restored, "summary")
    assert "**HNR:** unavailable" in display.render_markdown(restored, "summary")
    output = StringIO()
    monkeypatch.setattr(display, "console", Console(file=output, width=200))
    display.render_analysis(restored, "summary")
    assert "HNR unavailable" in output.getvalue()
    vector = export_feature_vector(restored)
    assert np.isnan(vector.values[vector.names.index("hnr_mean_db")])

@pytest.mark.parametrize("whole", [True, False])
def test_per_vowel_method_version_does_not_relabel_whole_recording(
    sine_200hz, monkeypatch, whole
):
    from vocal_analyzer.engine.method_versions import method_version
    from vocal_analyzer.models.results import FormantAggregate, PerVowelFormantAnalysis

    formants = FormantResult(
        whole_recording=WholeRecordingFormantAnalysis(400, 1500, 2500, 10) if whole else None,
        per_vowel=PerVowelFormantAnalysis(FormantAggregate(450, 1550, 2550)),
    )
    monkeypatch.setattr(analyzer_module, "extract_formants", lambda *args, **kwargs: formants)
    config = AnalysisConfig(optimize_formant_ceiling=False)
    result = analyze_sound(sine_200hz, config=config, file_path="test.wav")
    versions = result.analysis_method_version
    per_vowel_f1 = "formants.per_vowel.aggregate.f1_median"
    assert method_version(versions, per_vowel_f1) == ANALYSIS_METHOD_VERSIONS[per_vowel_f1]
    assert method_version(versions, "formants.f1_median") == ("1" if whole else "2")
    assert method_version(versions, "formant_dispersion_hz") == "1"


@pytest.mark.parametrize("corridor", [True, False])
def test_ceiling_search_stamps_the_corrected_formant_method(sine_200hz, corridor):
    from vocal_analyzer.engine.method_versions import method_version

    config = AnalysisConfig(optimize_formant_ceiling=corridor)
    result = analyze_sound(sine_200hz, config=config, file_path="test.wav")
    versions = result.analysis_method_version
    assert method_version(versions, "formants.formant_dispersion_hz") == ("2" if corridor else "1")
    assert method_version(versions, "formants.vtl_cm") == ("2" if corridor else "1")
    for i in (1, 2, 3):
        assert method_version(versions, f"formants.f{i}_median") == ("3" if corridor else "1")
