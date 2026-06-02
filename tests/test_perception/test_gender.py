from __future__ import annotations

import pytest

from vocal_analyzer.perception.gender import (
    GENDER_PERCEPTION_MODEL_NAME,
    GENDER_PERCEPTION_MODEL_VERSION,
    GENDER_PERCEPTION_NOT_BLESSED_REASON,
    GENDER_PERCEPTION_VALIDATION_BOUNDARY,
    GenderPerceptionArtifactMetadata,
    build_gender_perception_status,
)


def test_gender_perception_status_is_unavailable_without_blessed_artifact() -> None:
    status = build_gender_perception_status()

    assert status == {
        "schema_version": "gender-perception-status-v1",
        "available": False,
        "evidence_status": "experimental",
        "reason": GENDER_PERCEPTION_NOT_BLESSED_REASON,
        "required_model_version": GENDER_PERCEPTION_MODEL_VERSION,
        "validation_boundary": GENDER_PERCEPTION_VALIDATION_BOUNDARY,
    }
    forbidden_readout_keys = {
        "score",
        "label",
        "classification",
        "probability",
        "perceived_gender",
    }
    assert forbidden_readout_keys.isdisjoint(status)


def test_gender_perception_status_can_only_be_available_with_valid_metadata() -> None:
    artifact = GenderPerceptionArtifactMetadata(
        model_name=GENDER_PERCEPTION_MODEL_NAME,
        model_version=GENDER_PERCEPTION_MODEL_VERSION,
        uncertainty_mae=9.5,
        reliability_floor_met=True,
        held_out_floor_met=True,
    )

    status = build_gender_perception_status(artifact)

    assert status["available"] is True
    assert status["model_version"] == GENDER_PERCEPTION_MODEL_VERSION
    assert status["uncertainty_mae"] == 9.5
    assert "classification" not in status


def test_gender_perception_artifact_rejects_unmet_reliability_floor() -> None:
    with pytest.raises(ValueError, match="reliability floor"):
        GenderPerceptionArtifactMetadata(
            model_name=GENDER_PERCEPTION_MODEL_NAME,
            model_version=GENDER_PERCEPTION_MODEL_VERSION,
            uncertainty_mae=9.5,
            reliability_floor_met=False,
            held_out_floor_met=True,
        )
