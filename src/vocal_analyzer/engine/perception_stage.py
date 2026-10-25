"""The PVQD voice-quality perception step of an analysis.

It runs after the acoustic measures are on the result, because the perception
model reads them, and records why a prediction is missing when there is none.
"""

from __future__ import annotations

import logging
from typing import Final

from vocal_analyzer.models.results import AnalysisResult, MetricEvidence
from vocal_analyzer.perception.pvqd_voice_quality import (
    PVQDArtifactError,
    predict_pvqd_voice_quality,
)

logger = logging.getLogger(__name__)

# PVQD voice-quality perception step fails at runtime (a corrupt/unreadable
# artifact or a domain prediction failure). The detailed reason code still lives
# in ``metric_evidence["voice_quality_perception"]``; this string makes the
# failure visible to CLI/web surfaces that render ``measurement_warnings`` so it
# is no longer a silent gap. Benign cases (no artifact installed, perception
# disabled) intentionally do NOT add this warning.
VOICE_QUALITY_PERCEPTION_FAILED_WARNING: Final[str] = (
    "Voice-quality perception was unsuccessful for this recording."
)


def attach_voice_quality_perception(
    result: AnalysisResult,
    *,
    enabled: bool,
    file_path: str,
) -> None:
    """Attach the PVQD perception prediction, or a structured unavailable signal.

    Runtime perception failures must never crash analysis, but degrading every
    failure to ``voice_quality_perception=None`` hides *why* it is missing from
    UI/API clients. This records a ``metric_evidence["voice_quality_perception"]``
    reason code so clients can distinguish a disabled model, a missing artifact,
    a corrupt/schema-drifted artifact, and a runtime prediction failure. The
    successful path leaves no evidence entry: the prediction itself carries its
    metadata, and an absent entry means "available".
    """
    if not enabled:
        result.metric_evidence["voice_quality_perception"] = MetricEvidence(
            confidence="unavailable",
            reasons=("perception_disabled",),
        )
        return
    try:
        prediction = predict_pvqd_voice_quality(result)
    except PVQDArtifactError:
        # Present-but-corrupt artifact: an environment defect, not a benign
        # missing model. Surface it distinctly from a domain prediction failure.
        logger.exception(
            "PVQD voice-quality perception artifact is invalid for %s; continuing without it.",
            file_path,
        )
        result.metric_evidence["voice_quality_perception"] = MetricEvidence(
            confidence="unavailable",
            reasons=("perception_artifact_invalid",),
        )
        result.measurement_warnings.append(VOICE_QUALITY_PERCEPTION_FAILED_WARNING)
        return
    except Exception:
        # Domain prediction failure (e.g. feature schema mismatch, model
        # arithmetic). Isolated so analysis still returns, but flagged.
        logger.exception(
            "PVQD voice-quality perception prediction failed for %s; continuing without it.",
            file_path,
        )
        result.metric_evidence["voice_quality_perception"] = MetricEvidence(
            confidence="unavailable",
            reasons=("perception_prediction_failed",),
        )
        result.measurement_warnings.append(VOICE_QUALITY_PERCEPTION_FAILED_WARNING)
        return
    if prediction is None:
        # Preserve specific eligibility refusals from the predictor.
        result.metric_evidence.setdefault(
            "voice_quality_perception",
            MetricEvidence(
                confidence="unavailable",
                reasons=("perception_artifact_missing",),
            ),
        )
        return
    result.voice_quality_perception = prediction
