from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

import vocal_analyzer.perception.pvqd_voice_quality as pvqd_module
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.perception.features import FEATURE_NAMES
from vocal_analyzer.perception.models import RidgeModel
from vocal_analyzer.perception.pvqd_voice_quality import (
    PVQD_VALIDATION_BOUNDARY,
    PVQD_VOICE_QUALITY_ARTIFACT_SCHEMA_VERSION,
    PVQD_VOICE_QUALITY_MODEL_NAME,
    PVQD_VOICE_QUALITY_MODEL_VERSION,
    PVQD_VOICE_QUALITY_TARGET_NAMES,
    PVQDArtifactError,
    PVQDVoiceQualityArtifact,
    _load_default_pvqd_voice_quality_artifact,
    load_pvqd_voice_quality_artifact,
    predict_pvqd_voice_quality,
)

FIXTURE = Path("tests/fixtures/perception_analysis_result.json")
METHOD_2_HARMONICS = {"corrected_h1_h2_db": "2", "h1_a3_db": "2"}
# What a production analysis (formant ceiling search on) records (ADR 0013).
CURRENT_PIPELINE_METHODS = {
    "formants.formant_dispersion_hz": "5",
    "formants.vtl_cm": "5",
    "formants.f1_median": "7",
    "formants.f2_median": "7",
    "formants.f3_median": "7",
    "corrected_h1_h2_db": "4",
    "h1_a3_db": "4",
    "residual_h1_db": "2",
    "formants.per_vowel.aggregate.f1_median": "8",
    "formants.per_vowel.aggregate.f2_median": "8",
    "formants.per_vowel.aggregate.f3_median": "8",
    "formants.per_vowel.evidence.segment_count": "5",
    "formants.per_vowel.evidence.vowel_class_count": "5",
    "formants.per_vowel.evidence.mean_stability": "5",
}


def _result() -> AnalysisResult:
    """The perception fixture, measured with method 2 of the harmonic corrections."""
    result = AnalysisResult.from_dict(json.loads(FIXTURE.read_text()))
    result.analysis_method_version = dict(METHOD_2_HARMONICS)
    result.formants.reduced_order_search_ran = False
    result.formants.f4_refit_adopted = False
    return result


class _FakeResource:
    """Minimal importlib.resources Traversable stand-in for one resource file.

    ``text`` is the artifact body; ``read_error`` (if set) is raised from
    ``read_text`` to model a present-but-unreadable artifact.
    """

    def __init__(self, text: str | None, read_error: Exception | None = None) -> None:
        self._text = text
        self._read_error = read_error

    def joinpath(self, _name: str) -> _FakeResource:
        return self

    def read_text(self, *args: object, **kwargs: object) -> str:
        if self._read_error is not None:
            raise self._read_error
        if self._text is None:
            raise FileNotFoundError("artifact not installed")
        return self._text


def _artifact_payload() -> dict[str, object]:
    model = RidgeModel(
        feature_names=FEATURE_NAMES,
        target_names=PVQD_VOICE_QUALITY_TARGET_NAMES,
        coefficients=np.zeros((len(PVQD_VOICE_QUALITY_TARGET_NAMES), len(FEATURE_NAMES))),
        intercepts=np.asarray([10.0, 20.0, 30.0, 40.0]),
        imputation_values=np.zeros(len(FEATURE_NAMES)),
        alpha=1.0,
    )
    return {
        "schema_version": PVQD_VOICE_QUALITY_ARTIFACT_SCHEMA_VERSION,
        "model_name": PVQD_VOICE_QUALITY_MODEL_NAME,
        "model_version": PVQD_VOICE_QUALITY_MODEL_VERSION,
        "evidence_status": "externally_validated",
        "validation_boundary": PVQD_VALIDATION_BOUNDARY,
        "file_count": 296,
        "method_versions": dict(METHOD_2_HARMONICS),
        "uncertainty_mae": 6.5,
        "target_mae": {target_name: 6.5 for target_name in PVQD_VOICE_QUALITY_TARGET_NAMES},
        "model": model.to_dict(),
    }


def test_pvqd_voice_quality_artifact_loads_from_path(tmp_path: Path) -> None:
    artifact_path = tmp_path / "pvqd_voice_quality.json"
    artifact_path.write_text(json.dumps(_artifact_payload()))

    artifact = load_pvqd_voice_quality_artifact(artifact_path)

    assert artifact is not None
    assert artifact.model_name == PVQD_VOICE_QUALITY_MODEL_NAME
    assert artifact.model_version == PVQD_VOICE_QUALITY_MODEL_VERSION
    assert artifact.file_count == 296
    assert artifact.validation_boundary == PVQD_VALIDATION_BOUNDARY


def test_predict_pvqd_voice_quality_uses_blessed_model_metadata() -> None:
    artifact = PVQDVoiceQualityArtifact.from_dict(_artifact_payload())
    result = _result()

    prediction = predict_pvqd_voice_quality(result, artifact)

    assert prediction is not None
    assert prediction.severity == 10.0
    assert prediction.roughness == 20.0
    assert prediction.breathiness == 30.0
    assert prediction.strain == 40.0
    assert prediction.uncertainty_mae == 6.5
    assert prediction.model_name == PVQD_VOICE_QUALITY_MODEL_NAME
    assert prediction.model_version == PVQD_VOICE_QUALITY_MODEL_VERSION
    assert prediction.evidence_status == "externally_validated"


def _patch_default_artifact_resource(
    monkeypatch: pytest.MonkeyPatch,
    text: str | None,
    *,
    read_error: Exception | None = None,
) -> None:
    monkeypatch.setattr(
        pvqd_module,
        "files",
        lambda _package: _FakeResource(text, read_error=read_error),
    )
    _load_default_pvqd_voice_quality_artifact.cache_clear()


def test_load_default_artifact_returns_none_when_not_installed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A missing artifact is benign: FileNotFoundError degrades to None so the
    # analyzer can treat "model not installed" as an expected configuration.
    _patch_default_artifact_resource(monkeypatch, None)
    try:
        assert _load_default_pvqd_voice_quality_artifact() is None
    finally:
        _load_default_pvqd_voice_quality_artifact.cache_clear()


def test_load_default_artifact_raises_on_corrupt_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A present-but-unparsable artifact is an environment defect, not a missing
    # model, so it is wrapped and re-raised rather than silently degraded.
    _patch_default_artifact_resource(monkeypatch, "{not valid json")
    try:
        with pytest.raises(PVQDArtifactError, match="corrupt or schema-drifted"):
            _load_default_pvqd_voice_quality_artifact()
    finally:
        _load_default_pvqd_voice_quality_artifact.cache_clear()


@pytest.mark.parametrize(
    "read_error",
    [
        PermissionError("denied"),
        IsADirectoryError("is a directory"),
        UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte"),
        OSError("disk error"),
    ],
)
def test_load_default_artifact_raises_when_present_but_unreadable(
    monkeypatch: pytest.MonkeyPatch,
    read_error: Exception,
) -> None:
    # A present-but-unreadable artifact (bad permissions, a directory, non-UTF-8
    # bytes, generic I/O error) is an environment defect, not a missing model.
    # It must surface as PVQDArtifactError so the analyzer labels it
    # perception_artifact_invalid rather than perception_prediction_failed.
    _patch_default_artifact_resource(monkeypatch, None, read_error=read_error)
    try:
        with pytest.raises(PVQDArtifactError, match="present but"):
            _load_default_pvqd_voice_quality_artifact()
    finally:
        _load_default_pvqd_voice_quality_artifact.cache_clear()


def test_load_default_artifact_raises_on_schema_drift(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Parses as JSON but fails artifact invariants (drifted model_name): also an
    # environment defect surfaced as PVQDArtifactError, with the original
    # ValueError preserved as the cause for debugging.
    payload = _artifact_payload()
    payload["model_name"] = "not-the-pvqd-model"
    _patch_default_artifact_resource(monkeypatch, json.dumps(payload))
    try:
        with pytest.raises(PVQDArtifactError) as excinfo:
            _load_default_pvqd_voice_quality_artifact()
    finally:
        _load_default_pvqd_voice_quality_artifact.cache_clear()
    assert isinstance(excinfo.value.__cause__, ValueError)


def test_predict_pvqd_voice_quality_refuses_feature_schema_mismatch() -> None:
    payload = _artifact_payload()
    model_payload = payload["model"]
    assert isinstance(model_payload, dict)
    drifted_names = list(FEATURE_NAMES)
    drifted_names[0] = "renamed_feature"
    model_payload["feature_names"] = drifted_names
    artifact = PVQDVoiceQualityArtifact.from_dict(payload)
    result = _result()

    assert predict_pvqd_voice_quality(result, artifact) is None
    assert result.metric_evidence["voice_quality_perception"].reasons == (
        "perception_schema_mismatch",
    )


def test_predict_pvqd_voice_quality_clips_to_cape_v_scale() -> None:
    payload = _artifact_payload()
    model_payload = payload["model"]
    assert isinstance(model_payload, dict)
    model_payload["intercepts"] = [-10.0, 20.0, 110.0, 40.0]
    artifact = PVQDVoiceQualityArtifact.from_dict(payload)
    result = _result()

    prediction = predict_pvqd_voice_quality(result, artifact)

    assert prediction is not None
    assert prediction.severity == 0.0
    assert prediction.breathiness == 100.0


@pytest.mark.parametrize("missing", ["all", "critical"])
def test_pvqd_refuses_unusable_features(monkeypatch, missing):
    from vocal_analyzer.perception.features import FeatureVector

    artifact = PVQDVoiceQualityArtifact.from_dict(_artifact_payload())
    result = _result()
    values = tuple(
        float("nan") if missing == "all" or name in pvqd_module.CRITICAL_FEATURE_NAMES else 1.0
        for name in FEATURE_NAMES
    )
    monkeypatch.setattr(
        pvqd_module, "export_feature_vector", lambda _: FeatureVector(FEATURE_NAMES, values)
    )
    assert predict_pvqd_voice_quality(result, artifact) is None
    assert result.metric_evidence["voice_quality_perception"].reasons == ("insufficient_features",)


@pytest.mark.parametrize("condition", ["clipping", "duration", "voiced"])
def test_pvqd_refuses_low_signal_quality(condition):
    from dataclasses import replace

    from vocal_analyzer.models.results import MetricEvidence

    artifact = PVQDVoiceQualityArtifact.from_dict(_artifact_payload())
    result = _result()
    if condition == "duration":
        result.audio_info = replace(result.audio_info, duration_seconds=0.5)
    elif condition == "voiced":
        result.pitch = replace(result.pitch, percentage_voiced=0.1)
    else:
        result.metric_evidence["voice_quality"] = MetricEvidence(
            confidence="low", reasons=("clipping_detected",)
        )
    assert predict_pvqd_voice_quality(result, artifact) is None
    assert result.metric_evidence["voice_quality_perception"].reasons == ("low_signal_quality",)


def test_low_snr_refusal_shows_reason_in_perception_row():
    from dataclasses import replace

    from vocal_analyzer.summaries.metric_registry import build_metric_displays

    result = _result()
    result.audio_info = replace(result.audio_info, estimated_snr_db=10.0)
    result.voice_quality_perception = predict_pvqd_voice_quality(
        result, PVQDVoiceQualityArtifact.from_dict(_artifact_payload())
    )

    row = next(m for m in build_metric_displays(result) if m.key == "voice_quality_perception")
    assert row.value is None
    assert row.extras["unavailable_note"] == "low signal quality"


def test_pvqd_missing_artifact_has_distinct_reason(monkeypatch):
    result = _result()
    monkeypatch.setattr(pvqd_module, "load_pvqd_voice_quality_artifact", lambda: None)
    assert predict_pvqd_voice_quality(result) is None
    assert result.metric_evidence["voice_quality_perception"].reasons == (
        "perception_artifact_missing",
    )


def test_pvqd_partial_coverage_downgrades_evidence():
    from dataclasses import replace

    from vocal_analyzer.summaries.metric_registry import (
        build_metric_displays,
        metric_display_to_dict,
    )

    result = _result()
    result.voice_quality = replace(result.voice_quality, alpha_ratio_db=None)
    result.voice_quality_perception = predict_pvqd_voice_quality(
        result, PVQDVoiceQualityArtifact.from_dict(_artifact_payload())
    )
    assert result.voice_quality_perception.evidence_status == "experimental"
    restored = AnalysisResult.from_dict(result.to_dict())
    assert restored.voice_quality_perception.evidence_status == "experimental"
    metric = next(m for m in build_metric_displays(result) if m.key == "voice_quality_perception")
    assert metric_display_to_dict(metric)["extras"]["evidence_status"]["tier"] == "experimental"


def test_artifact_without_declared_methods_does_not_load():
    payload = _artifact_payload()
    del payload["method_versions"]

    with pytest.raises(ValueError, match="method_versions"):
        PVQDVoiceQualityArtifact.from_dict(payload)


@pytest.mark.parametrize(
    ("retried", "evidence_status", "tier"),
    [
        (False, "externally_validated", "externally validated perception"),
        (True, "experimental", "experimental"),
    ],
    ids=["search", "surplus-pole-retry"],
)
def test_shipped_artifact_predicts_for_current_pipeline_result(retried, evidence_status, tier):
    from vocal_analyzer.models.profiles import profile_for
    from vocal_analyzer.summaries.presentation import present_metrics

    _load_default_pvqd_voice_quality_artifact.cache_clear()
    artifact = load_pvqd_voice_quality_artifact()
    result = _result()
    result.analysis_method_version = dict(CURRENT_PIPELINE_METHODS)
    result.formants.ceiling_search_ran = True
    result.formants.reduced_order_search_ran = retried

    result.voice_quality_perception = predict_pvqd_voice_quality(result, artifact)

    assert result.voice_quality_perception is not None
    assert result.voice_quality_perception.model_version == "pvqd-perception-v3"
    assert result.voice_quality_perception.evidence_status == evidence_status
    assert "voice_quality_perception" not in result.metric_evidence
    stored = result.to_dict()["voice_quality_perception"]
    assert stored["evidence_status"] == evidence_status
    payload = present_metrics(result, profile_for(result.goal_profile))
    metric = next(m for m in payload["metrics"] if m["key"] == "voice_quality_perception")
    assert metric["extras"]["evidence_status"]["tier"] == tier
    summary = next(
        m for m in payload["evidence_status"]["metrics"] if m["key"] == "voice_quality_perception"
    )
    assert summary["tier"] == tier


@pytest.mark.parametrize(
    ("retried", "refit", "evidence_status"),
    [
        (False, False, "externally_validated"),
        (True, False, "experimental"),
        (None, False, "experimental"),
        (False, True, "experimental"),
        (False, None, "experimental"),
    ],
    ids=["neither", "retry", "retry-unknown", "f4-refit", "f4-refit-unknown"],
)
def test_a_recording_measured_through_a_search_branch_few_rated_recordings_took_is_experimental(
    retried, refit, evidence_status
):
    result = _result()
    result.formants.reduced_order_search_ran = retried
    result.formants.f4_refit_adopted = refit
    artifact = PVQDVoiceQualityArtifact.from_dict(_artifact_payload())

    prediction = predict_pvqd_voice_quality(result, artifact)

    assert prediction is not None
    assert prediction.evidence_status == evidence_status


@pytest.mark.parametrize(
    "methods",
    [
        {"corrected_h1_h2_db": "3", "h1_a3_db": "3"},
        {"corrected_h1_h2_db": "2", "h1_a3_db": "1"},
    ],
)
def test_artifact_refuses_method_versions_it_was_not_trained_on(methods):
    result = _result()
    result.analysis_method_version = methods
    artifact = PVQDVoiceQualityArtifact.from_dict(_artifact_payload())

    assert predict_pvqd_voice_quality(result, artifact) is None
    assert result.metric_evidence["voice_quality_perception"].reasons == ("incompatible_model",)


@pytest.mark.parametrize(
    "field",
    [
        "corrected_h1_h2_db",
        "h1_a3_db",
        "formants.per_vowel.aggregate.f1_median",
        # Version 1 here means the formant ceiling search was off.
        "formants.formant_dispersion_hz",
    ],
)
def test_shipped_artifact_refuses_other_measurement_method(field):
    _load_default_pvqd_voice_quality_artifact.cache_clear()
    artifact = load_pvqd_voice_quality_artifact()
    result = _result()
    result.analysis_method_version = {**CURRENT_PIPELINE_METHODS, field: "1"}

    assert artifact is not None
    assert predict_pvqd_voice_quality(result, artifact) is None
    assert result.metric_evidence["voice_quality_perception"].reasons == ("incompatible_model",)


@pytest.mark.parametrize(
    "field",
    [
        "pitch.median",
        "harmonicity.mean_hnr_db",
        "voice_quality.cpps_db",
        "voice_quality.raw_h1_h2_db",
        "voice_quality.jitter_local_percent",
        "voice_quality.shimmer_local_percent",
        "voice_quality.alpha_ratio_db",
        "voice_quality.hammarberg_index_db",
        "voice_quality.spectral_slope_db_per_oct",
    ],
)
def test_shipped_artifact_refuses_bumped_baseline_feature_method(field):
    _load_default_pvqd_voice_quality_artifact.cache_clear()
    artifact = load_pvqd_voice_quality_artifact()
    result = _result()
    result.analysis_method_version = {**CURRENT_PIPELINE_METHODS, field: "2"}

    assert artifact is not None
    assert predict_pvqd_voice_quality(result, artifact) is None
    assert result.metric_evidence["voice_quality_perception"].reasons == ("incompatible_model",)


SPEECH_WAV = Path(__file__).resolve().parents[2] / "spikes" / "fixtures" / "cmu-slt-a0001.wav"


@pytest.mark.parametrize(
    ("max_formant", "rated"),
    [(None, True), (5500.0, False)],
)
def test_shipped_artifact_rates_only_searched_ceiling_analyses(max_formant, rated):
    from vocal_analyzer.engine.analyzer import AnalysisConfig, analyze_sound
    from vocal_analyzer.engine.audio import load_audio

    _load_default_pvqd_voice_quality_artifact.cache_clear()
    artifact = load_pvqd_voice_quality_artifact()
    result = analyze_sound(
        load_audio(SPEECH_WAV),
        config=AnalysisConfig(max_formant=max_formant),
        file_path=str(SPEECH_WAV),
    )

    prediction = predict_pvqd_voice_quality(result, artifact)

    if rated:
        assert prediction is not None
        assert prediction.model_version == "pvqd-perception-v3"
    else:
        assert prediction is None
        assert result.metric_evidence["voice_quality_perception"].reasons == ("incompatible_model",)


def test_artifact_declaring_method_2_refuses_method_1_result():
    result = _result()
    result.analysis_method_version = "1"
    artifact = PVQDVoiceQualityArtifact.from_dict(_artifact_payload())

    assert predict_pvqd_voice_quality(result, artifact) is None
    assert result.metric_evidence["voice_quality_perception"].reasons == ("incompatible_model",)


def test_artifact_rejects_non_string_method_version():
    payload = _artifact_payload()
    payload["method_versions"] = {"h1_a3_db": 2}

    with pytest.raises(ValueError, match="method_versions"):
        PVQDVoiceQualityArtifact.from_dict(payload)
