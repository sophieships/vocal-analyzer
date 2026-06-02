from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.perception.features import FEATURE_NAMES
from vocal_analyzer.perception.models import RidgeModel
from vocal_analyzer.perception.pvqd_voice_quality import (
    PVQD_VALIDATION_BOUNDARY,
    PVQD_VOICE_QUALITY_ARTIFACT_SCHEMA_VERSION,
    PVQD_VOICE_QUALITY_MODEL_NAME,
    PVQD_VOICE_QUALITY_MODEL_VERSION,
    PVQD_VOICE_QUALITY_TARGET_NAMES,
    PVQDVoiceQualityArtifact,
    load_pvqd_voice_quality_artifact,
    predict_pvqd_voice_quality,
)

FIXTURE = Path("tests/fixtures/perception_analysis_result.json")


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
        "uncertainty_mae": 6.5,
        "target_mae": {
            target_name: 6.5 for target_name in PVQD_VOICE_QUALITY_TARGET_NAMES
        },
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
    result = AnalysisResult.from_dict(json.loads(FIXTURE.read_text()))

    prediction = predict_pvqd_voice_quality(result, artifact)

    assert prediction is not None
    assert prediction.severity == 10.0
    assert prediction.roughness == 20.0
    assert prediction.breathiness == 30.0
    assert prediction.strain == 40.0
    assert prediction.uncertainty_mae == 6.5
    assert prediction.model_name == PVQD_VOICE_QUALITY_MODEL_NAME
    assert prediction.model_version == PVQD_VOICE_QUALITY_MODEL_VERSION


def test_predict_pvqd_voice_quality_clips_to_cape_v_scale() -> None:
    payload = _artifact_payload()
    model_payload = payload["model"]
    assert isinstance(model_payload, dict)
    model_payload["intercepts"] = [-10.0, 20.0, 110.0, 40.0]
    artifact = PVQDVoiceQualityArtifact.from_dict(payload)
    result = AnalysisResult.from_dict(json.loads(FIXTURE.read_text()))

    prediction = predict_pvqd_voice_quality(result, artifact)

    assert prediction is not None
    assert prediction.severity == 0.0
    assert prediction.breathiness == 100.0
