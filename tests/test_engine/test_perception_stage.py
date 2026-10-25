"""Tests for the voice-quality perception step of ``analyze_workspace``."""

import parselmouth
import pytest

import vocal_analyzer.engine.perception_stage as perception_stage
from vocal_analyzer.engine.analyzer import (
    AnalysisConfig,
    analyze_workspace,
    prepare_analysis_workspace,
)
from vocal_analyzer.engine.perception_stage import VOICE_QUALITY_PERCEPTION_FAILED_WARNING
from vocal_analyzer.models.results import VoiceQualityPerceptionResult
from vocal_analyzer.perception.pvqd_voice_quality import PVQDArtifactError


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

    monkeypatch.setattr(perception_stage, "predict_pvqd_voice_quality", fail_predict)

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

    monkeypatch.setattr(perception_stage, "predict_pvqd_voice_quality", fail_predict)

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
    assert VOICE_QUALITY_PERCEPTION_FAILED_WARNING in result.measurement_warnings


def test_analyze_workspace_flags_missing_voice_quality_perception_artifact(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = AnalysisConfig(adaptive_pitch=False, optimize_formant_ceiling=False)
    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="test.wav")

    # ``predict_pvqd_voice_quality`` returns None when no artifact is installed.
    monkeypatch.setattr(perception_stage, "predict_pvqd_voice_quality", lambda _result: None)

    result = analyze_workspace(workspace, config=config)

    assert result.voice_quality_perception is None
    evidence = result.metric_evidence["voice_quality_perception"]
    assert evidence.confidence == "unavailable"
    assert evidence.reasons == ("perception_artifact_missing",)
    # A missing artifact is a benign, expected configuration — not a runtime
    # failure — so it must NOT raise a user-facing measurement warning.
    assert (
        VOICE_QUALITY_PERCEPTION_FAILED_WARNING not in result.measurement_warnings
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

    monkeypatch.setattr(perception_stage, "predict_pvqd_voice_quality", raise_artifact_error)

    with caplog.at_level("ERROR"):
        result = analyze_workspace(workspace, config=config)

    assert result.voice_quality_perception is None
    assert "PVQD voice-quality perception artifact is invalid for bad.wav" in caplog.text
    evidence = result.metric_evidence["voice_quality_perception"]
    assert evidence.confidence == "unavailable"
    assert evidence.reasons == ("perception_artifact_invalid",)
    # A present-but-corrupt artifact is a runtime failure too, so it also adds
    # the user-facing measurement warning.
    assert VOICE_QUALITY_PERCEPTION_FAILED_WARNING in result.measurement_warnings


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
        VOICE_QUALITY_PERCEPTION_FAILED_WARNING not in result.measurement_warnings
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
    monkeypatch.setattr(perception_stage, "predict_pvqd_voice_quality", lambda _result: expected)

    result = analyze_workspace(workspace, config=config)

    assert result.voice_quality_perception is expected
    assert "voice_quality_perception" not in result.metric_evidence
