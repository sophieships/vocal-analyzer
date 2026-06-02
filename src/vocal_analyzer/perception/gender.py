"""Hard gate for perceived-gender model predictions.

No perceived-gender score is product-visible until a blessed model artifact
exists with held-out uncertainty and reliability metadata. Today this module
therefore returns an unavailable status instead of a prediction.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import Any, Final, Literal, cast

logger = logging.getLogger(__name__)

GENDER_PERCEPTION_STATUS_SCHEMA_VERSION: Final[str] = "gender-perception-status-v1"
GENDER_PERCEPTION_MODEL_NAME: Final[str] = "gender-perception"
GENDER_PERCEPTION_MODEL_VERSION: Final[str] = "gender-perception-v1"
GENDER_PERCEPTION_ARTIFACT_SCHEMA_VERSION: Final[str] = "gender-perception-artifact-v1"
GENDER_PERCEPTION_ARTIFACT_RESOURCE: Final[str] = "artifacts/gender_perception_v1.json"
GENDER_PERCEPTION_VALIDATION_BOUNDARY: Final[str] = (
    "Perceived-gender prediction is unavailable until a consented rating corpus, "
    "rater reliability floors, speaker-grouped held-out metrics, and uncertainty "
    "are blessed for gender-perception-v1."
)
GENDER_PERCEPTION_NOT_BLESSED_REASON: Final[str] = (
    "gender_perception_model_not_blessed"
)
GenderPerceptionEvidenceStatus = Literal["experimental", "externally_validated"]


@dataclass(frozen=True)
class GenderPerceptionArtifactMetadata:
    """Minimal metadata required before a gender-perception model may ship."""

    model_name: str
    model_version: str
    uncertainty_mae: float
    reliability_floor_met: bool
    held_out_floor_met: bool
    schema_version: str = GENDER_PERCEPTION_ARTIFACT_SCHEMA_VERSION
    evidence_status: GenderPerceptionEvidenceStatus = "externally_validated"
    validation_boundary: str = GENDER_PERCEPTION_VALIDATION_BOUNDARY

    def __post_init__(self) -> None:
        if self.schema_version != GENDER_PERCEPTION_ARTIFACT_SCHEMA_VERSION:
            raise ValueError(
                f"Unsupported gender-perception artifact schema {self.schema_version!r}"
            )
        if self.model_name != GENDER_PERCEPTION_MODEL_NAME:
            raise ValueError("gender-perception artifact has unexpected model_name")
        if self.model_version != GENDER_PERCEPTION_MODEL_VERSION:
            raise ValueError("gender-perception artifact has unexpected model_version")
        if self.evidence_status != "externally_validated":
            raise ValueError("gender-perception artifact must be externally validated")
        if self.validation_boundary != GENDER_PERCEPTION_VALIDATION_BOUNDARY:
            raise ValueError("gender-perception validation boundary text drifted")
        if self.uncertainty_mae < 0.0:
            raise ValueError("uncertainty_mae must be non-negative")
        if not self.reliability_floor_met:
            raise ValueError("gender-perception artifact failed reliability floor")
        if not self.held_out_floor_met:
            raise ValueError("gender-perception artifact failed held-out floor")

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> GenderPerceptionArtifactMetadata:
        return cls(
            model_name=str(data.get("model_name", "")),
            model_version=str(data.get("model_version", "")),
            uncertainty_mae=float(data["uncertainty_mae"]),
            reliability_floor_met=bool(data.get("reliability_floor_met", False)),
            held_out_floor_met=bool(data.get("held_out_floor_met", False)),
            schema_version=str(
                data.get(
                    "schema_version",
                    GENDER_PERCEPTION_ARTIFACT_SCHEMA_VERSION,
                )
            ),
            evidence_status=cast(
                GenderPerceptionEvidenceStatus,
                str(data.get("evidence_status", "externally_validated")),
            ),
            validation_boundary=str(
                data.get("validation_boundary", GENDER_PERCEPTION_VALIDATION_BOUNDARY)
            ),
        )


def load_gender_perception_artifact_metadata(
    artifact_path: Path | None = None,
) -> GenderPerceptionArtifactMetadata | None:
    """Load blessed gender-perception metadata, if a blessed artifact exists."""
    try:
        if artifact_path is not None:
            payload = cast(dict[str, Any], json.loads(artifact_path.read_text()))
        else:
            artifact = files("vocal_analyzer.perception").joinpath(
                GENDER_PERCEPTION_ARTIFACT_RESOURCE
            )
            payload = cast(dict[str, Any], json.loads(artifact.read_text()))
        return GenderPerceptionArtifactMetadata.from_dict(payload)
    except FileNotFoundError:
        return None
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        logger.exception("Failed to load blessed gender-perception artifact metadata.")
        return None


def build_gender_perception_status(
    artifact: GenderPerceptionArtifactMetadata | None = None,
) -> dict[str, object]:
    """Return the product-facing perceived-gender availability payload.

    The unavailable branch intentionally contains no score, label, probability,
    or classification fields. Tests lock that down so an unblessed model cannot
    leak a perceived-gender readout through the web payload.
    """
    resolved_artifact = artifact or load_gender_perception_artifact_metadata()
    if resolved_artifact is None:
        return {
            "schema_version": GENDER_PERCEPTION_STATUS_SCHEMA_VERSION,
            "available": False,
            "evidence_status": "experimental",
            "reason": GENDER_PERCEPTION_NOT_BLESSED_REASON,
            "required_model_version": GENDER_PERCEPTION_MODEL_VERSION,
            "validation_boundary": GENDER_PERCEPTION_VALIDATION_BOUNDARY,
        }
    return {
        "schema_version": GENDER_PERCEPTION_STATUS_SCHEMA_VERSION,
        "available": True,
        "evidence_status": resolved_artifact.evidence_status,
        "model_name": resolved_artifact.model_name,
        "model_version": resolved_artifact.model_version,
        "uncertainty_mae": resolved_artifact.uncertainty_mae,
        "validation_boundary": resolved_artifact.validation_boundary,
    }


__all__ = [
    "GENDER_PERCEPTION_ARTIFACT_SCHEMA_VERSION",
    "GENDER_PERCEPTION_MODEL_NAME",
    "GENDER_PERCEPTION_MODEL_VERSION",
    "GENDER_PERCEPTION_NOT_BLESSED_REASON",
    "GENDER_PERCEPTION_STATUS_SCHEMA_VERSION",
    "GENDER_PERCEPTION_VALIDATION_BOUNDARY",
    "GenderPerceptionArtifactMetadata",
    "build_gender_perception_status",
    "load_gender_perception_artifact_metadata",
]
