from __future__ import annotations

import json
from pathlib import Path

import pytest

from vocal_analyzer.perception.gender import (
    GENDER_PERCEPTION_ARTIFACT_SCHEMA_VERSION,
    GENDER_PERCEPTION_MODEL_NAME,
    GENDER_PERCEPTION_MODEL_VERSION,
    GENDER_PERCEPTION_NOT_BLESSED_REASON,
    GENDER_PERCEPTION_VALIDATION_BOUNDARY,
    GenderPerceptionArtifactMetadata,
    build_gender_perception_status,
    load_gender_perception_artifact_metadata,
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


def _valid_artifact_payload() -> dict[str, object]:
    return {
        "schema_version": GENDER_PERCEPTION_ARTIFACT_SCHEMA_VERSION,
        "model_name": GENDER_PERCEPTION_MODEL_NAME,
        "model_version": GENDER_PERCEPTION_MODEL_VERSION,
        "uncertainty_mae": 9.5,
        "reliability_floor_met": True,
        "held_out_floor_met": True,
        "evidence_status": "externally_validated",
        "validation_boundary": GENDER_PERCEPTION_VALIDATION_BOUNDARY,
    }


@pytest.mark.parametrize(
    ("field_name", "bad_value", "message"),
    [
        ("schema_version", "future-schema", "Unsupported"),
        ("model_name", "other-model", "model_name"),
        ("model_version", "gender-perception-v2", "model_version"),
        ("evidence_status", "experimental", "externally validated"),
        ("validation_boundary", "different boundary", "boundary"),
        ("uncertainty_mae", -1.0, "non-negative"),
        ("reliability_floor_met", False, "reliability floor"),
        ("held_out_floor_met", False, "held-out floor"),
    ],
)
def test_gender_perception_artifact_rejects_invalid_blessing_metadata(
    field_name: str,
    bad_value: object,
    message: str,
) -> None:
    payload = _valid_artifact_payload()
    payload[field_name] = bad_value

    with pytest.raises(ValueError, match=message):
        GenderPerceptionArtifactMetadata.from_dict(payload)


def test_load_gender_perception_artifact_metadata_from_disk(tmp_path: Path) -> None:
    artifact_path = tmp_path / "gender_perception_v1.json"
    artifact_path.write_text(json.dumps(_valid_artifact_payload()))

    artifact = load_gender_perception_artifact_metadata(artifact_path)

    assert artifact is not None
    assert artifact.model_name == GENDER_PERCEPTION_MODEL_NAME
    assert artifact.model_version == GENDER_PERCEPTION_MODEL_VERSION
