"""Runtime PVQD CAPE-V voice-quality perception predictions."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from functools import lru_cache
from importlib.resources import files
from pathlib import Path
from typing import cast

import numpy as np

from vocal_analyzer.engine.method_versions import method_version
from vocal_analyzer.engine.quality import SNR_WARNING_THRESHOLD_DB
from vocal_analyzer.models.results import (
    AnalysisResult,
    MetricEvidence,
    VoiceQualityPerceptionResult,
)
from vocal_analyzer.perception.features import (
    FEATURE_SCHEMA_VERSION,
    export_feature_vector,
)
from vocal_analyzer.perception.models import RidgeModel

logger = logging.getLogger(__name__)

PVQD_VOICE_QUALITY_MODEL_NAME = "pvqd-voice-quality"
PVQD_VOICE_QUALITY_MODEL_VERSION = "pvqd-perception-v3"
PVQD_VOICE_QUALITY_ARTIFACT_SCHEMA_VERSION = "pvqd-voice-quality-artifact-v2"
PVQD_VOICE_QUALITY_ARTIFACT_RESOURCE = "artifacts/pvqd_voice_quality_v3.json"
PVQD_VOICE_QUALITY_TARGET_NAMES = (
    "cape_v_severity",
    "cape_v_roughness",
    "cape_v_breathiness",
    "cape_v_strain",
)
MIN_FEATURE_COVERAGE = 0.8
CRITICAL_FEATURE_NAMES = (
    "hnr_mean_db",
    "voice_cpps_db",
    "voice_jitter_local_percent",
    "voice_shimmer_local_percent",
)

PVQD_VALIDATION_BOUNDARY = (
    "PVQD CAPE-V voice-quality ratings only; not perceived gender, clinical "
    "diagnosis, or treatment outcome validation."
)


class PVQDArtifactError(Exception):
    """A committed PVQD artifact exists but is corrupt or schema-drifted.

    Distinct from a benign missing artifact (``FileNotFoundError`` /
    ``None``): an artifact that is present but malformed is an environment
    defect that callers should surface, not silently degrade to "no model".
    """


@dataclass(frozen=True)
class PVQDVoiceQualityArtifact:
    """Blessed runtime model artifact with validation uncertainty metadata.

    ``method_versions`` are the measurement methods the model was trained and
    validated on. ``experimental_method_versions`` lists, per pinned field, other
    versions it accepts with an experimental evidence status because no rated
    recording was measured with them.
    """

    model_name: str
    model_version: str
    model: RidgeModel
    uncertainty_mae: float
    target_mae: dict[str, float]
    file_count: int
    method_versions: dict[str, str]
    experimental_method_versions: dict[str, list[str]]
    schema_version: str = PVQD_VOICE_QUALITY_ARTIFACT_SCHEMA_VERSION
    feature_schema_version: str = FEATURE_SCHEMA_VERSION
    evidence_status: str = "externally_validated"
    validation_boundary: str = PVQD_VALIDATION_BOUNDARY

    def __post_init__(self) -> None:
        if self.schema_version != PVQD_VOICE_QUALITY_ARTIFACT_SCHEMA_VERSION:
            raise ValueError(f"Unsupported PVQD artifact schema {self.schema_version!r}")
        if self.feature_schema_version != FEATURE_SCHEMA_VERSION:
            raise ValueError(f"Unsupported feature schema {self.feature_schema_version!r}")
        if self.model_name != PVQD_VOICE_QUALITY_MODEL_NAME:
            raise ValueError("PVQD voice-quality artifact has unexpected model_name")
        if self.model_version != PVQD_VOICE_QUALITY_MODEL_VERSION:
            raise ValueError("PVQD voice-quality artifact has unexpected model_version")
        if self.evidence_status != "externally_validated":
            raise ValueError("PVQD voice-quality artifact must be externally validated")
        if self.validation_boundary != PVQD_VALIDATION_BOUNDARY:
            raise ValueError("PVQD voice-quality artifact boundary text drifted")
        for field, versions in self.experimental_method_versions.items():
            if field not in self.method_versions or self.method_versions[field] in versions:
                raise ValueError(
                    f"experimental_method_versions[{field!r}] must list other versions "
                    "of a pinned measurement"
                )
        if self.file_count <= 0:
            raise ValueError("file_count must be positive")
        if not np.isfinite(self.uncertainty_mae) or self.uncertainty_mae < 0.0:
            raise ValueError("uncertainty_mae must be finite and non-negative")
        if self.model.target_names != PVQD_VOICE_QUALITY_TARGET_NAMES:
            raise ValueError("PVQD model target_names do not match CAPE-V targets")
        if set(self.target_mae) != set(PVQD_VOICE_QUALITY_TARGET_NAMES):
            raise ValueError("target_mae must contain every PVQD CAPE-V target")
        for target_name, mae in self.target_mae.items():
            if not np.isfinite(mae) or mae < 0.0:
                raise ValueError(f"target_mae[{target_name!r}] must be non-negative")

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> PVQDVoiceQualityArtifact:
        """Deserialize a committed PVQD voice-quality model artifact."""
        raw_model = data.get("model")
        if not isinstance(raw_model, dict):
            raise ValueError("PVQD voice-quality artifact requires a model mapping")
        raw_target_mae = data.get("target_mae")
        if not isinstance(raw_target_mae, dict):
            raise ValueError("PVQD voice-quality artifact requires target_mae")
        raw_method_versions = data.get("method_versions")
        if not isinstance(raw_method_versions, dict) or not all(
            isinstance(version, str) for version in raw_method_versions.values()
        ):
            raise ValueError("method_versions must map measurement names to version strings")
        raw_experimental = data.get("experimental_method_versions")
        if not isinstance(raw_experimental, dict) or not all(
            isinstance(versions, list) and all(isinstance(version, str) for version in versions)
            for versions in raw_experimental.values()
        ):
            raise ValueError(
                "experimental_method_versions must map measurement names to version lists"
            )
        return cls(
            model_name=str(data.get("model_name", "")),
            model_version=str(data.get("model_version", "")),
            model=RidgeModel.from_dict(cast(dict[str, object], raw_model)),
            uncertainty_mae=_required_float(data, "uncertainty_mae"),
            target_mae={
                str(target_name): _coerce_float_value(mae, f"target_mae[{target_name!r}]")
                for target_name, mae in raw_target_mae.items()
            },
            file_count=_required_int(data, "file_count"),
            method_versions={str(field): version for field, version in raw_method_versions.items()},
            experimental_method_versions={
                str(field): list(versions) for field, versions in raw_experimental.items()
            },
            schema_version=str(
                data.get(
                    "schema_version",
                    PVQD_VOICE_QUALITY_ARTIFACT_SCHEMA_VERSION,
                )
            ),
            feature_schema_version=str(data.get("feature_schema_version", FEATURE_SCHEMA_VERSION)),
            evidence_status=str(data.get("evidence_status", "externally_validated")),
            validation_boundary=str(data.get("validation_boundary", PVQD_VALIDATION_BOUNDARY)),
        )


def load_pvqd_voice_quality_artifact(
    artifact_path: Path | None = None,
) -> PVQDVoiceQualityArtifact | None:
    """Load the blessed PVQD voice-quality artifact, if one is available."""
    if artifact_path is not None:
        return PVQDVoiceQualityArtifact.from_dict(
            cast(dict[str, object], json.loads(artifact_path.read_text()))
        )
    return _load_default_pvqd_voice_quality_artifact()


@lru_cache(maxsize=1)
def _load_default_pvqd_voice_quality_artifact() -> PVQDVoiceQualityArtifact | None:
    """Load the packaged PVQD artifact.

    Returns ``None`` only when no artifact is installed (a benign,
    expected state). A present-but-corrupt artifact is an environment
    defect and is re-raised as :class:`PVQDArtifactError` so callers can
    distinguish "model not installed" from "artifact invalid" rather than
    silently degrading both to "no model".
    """
    artifact = files("vocal_analyzer.perception").joinpath(PVQD_VOICE_QUALITY_ARTIFACT_RESOURCE)
    try:
        raw_text = artifact.read_text()
    except FileNotFoundError:
        logger.info("No blessed PVQD voice-quality perception artifact is installed.")
        return None
    except (OSError, UnicodeDecodeError) as exc:
        # The artifact is present but cannot be read (permissions, not a file,
        # non-UTF-8 bytes). That is an environment defect like a corrupt
        # artifact, not a benign missing one, so surface it through the same
        # PVQDArtifactError channel rather than letting it escape uncaught and
        # be mislabeled as a domain prediction failure downstream.
        raise PVQDArtifactError(
            "Blessed PVQD voice-quality perception artifact is present but unreadable."
        ) from exc
    try:
        payload = cast(dict[str, object], json.loads(raw_text))
        return PVQDVoiceQualityArtifact.from_dict(payload)
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise PVQDArtifactError(
            "Blessed PVQD voice-quality perception artifact is corrupt or schema-drifted."
        ) from exc


def predict_pvqd_voice_quality(
    result: AnalysisResult,
    artifact: PVQDVoiceQualityArtifact | None = None,
) -> VoiceQualityPerceptionResult | None:
    """Predict PVQD-validated CAPE-V voice-quality ratings for one result."""
    resolved_artifact = artifact if artifact is not None else load_pvqd_voice_quality_artifact()
    if resolved_artifact is None:
        _refuse(result, "perception_artifact_missing")
        return None
    vector = export_feature_vector(result)
    if vector.names != resolved_artifact.model.feature_names:
        _refuse(result, "perception_schema_mismatch")
        return None
    other_methods = {
        field: stamped
        for field, version in resolved_artifact.method_versions.items()
        if (stamped := method_version(result.analysis_method_version, field)) != version
    }
    if any(
        stamped not in resolved_artifact.experimental_method_versions.get(field, ())
        for field, stamped in other_methods.items()
    ):
        _refuse(result, "incompatible_model")
        return None
    finite = np.isfinite(vector.as_array())
    if finite.mean() < MIN_FEATURE_COVERAGE or any(
        not finite[vector.names.index(name)] for name in CRITICAL_FEATURE_NAMES
    ):
        _refuse(result, "insufficient_features")
        return None
    quality_reasons = {
        reason for evidence in result.metric_evidence.values() for reason in evidence.reasons
    }
    snr = result.audio_info.estimated_snr_db
    if (
        (snr is not None and snr < SNR_WARNING_THRESHOLD_DB)
        or "clipping_detected" in quality_reasons
        or result.audio_info.duration_seconds < 1.0
        or result.pitch.percentage_voiced < 0.2
    ):
        _refuse(result, "low_signal_quality")
        return None
    # Externally validated only when every feature was measured with the
    # validated methods; imputing a feature from the PVQD training means or
    # measuring one with an unrated method makes the prediction experimental.
    # Only 5 rated recordings took the surplus-pole retry (#1128), so a
    # recording that took it stays experimental under the same method version.
    validated = (
        finite.all() and not other_methods and not result.formants.reduced_order_search_ran
    )
    prediction = resolved_artifact.model.predict(vector.as_array())[0]
    severity, roughness, breathiness, strain = np.clip(prediction, 0.0, 100.0)
    return VoiceQualityPerceptionResult(
        severity=float(severity),
        roughness=float(roughness),
        breathiness=float(breathiness),
        strain=float(strain),
        uncertainty_mae=resolved_artifact.uncertainty_mae,
        model_name=resolved_artifact.model_name,
        model_version=resolved_artifact.model_version,
        evidence_status="externally_validated" if validated else "experimental",
    )


def _refuse(result: AnalysisResult, reason: str) -> None:
    result.metric_evidence["voice_quality_perception"] = MetricEvidence(
        confidence="unavailable",
        reasons=(reason,),
    )
    return None


def _required_float(data: dict[str, object], field_name: str) -> float:
    return _coerce_float_value(data[field_name], field_name)


def _required_int(data: dict[str, object], field_name: str) -> int:
    value = data[field_name]
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field_name} must be an integer")
    return value


def _coerce_float_value(value: object, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} must be numeric")
    return float(value)
