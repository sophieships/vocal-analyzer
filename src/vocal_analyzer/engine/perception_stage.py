"""The PVQD voice-quality perception step of an analysis.

It runs after the acoustic measures are on the result, because the perception
model reads them, and records why a prediction is missing when there is none.
"""

from __future__ import annotations

import logging
from typing import Final

from vocal_analyzer.engine.saved_stage2 import stage2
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
    status = "disabled"
    if enabled:
        try:
            prediction = predict_pvqd_voice_quality(result)
        except PVQDArtifactError:
            logger.exception("PVQD voice-quality perception artifact is invalid for %s", file_path)
            status = "invalid"
        except Exception:
            logger.exception("PVQD voice-quality perception prediction failed for %s", file_path)
            status = "failed"
        else:
            if prediction is not None:
                result.voice_quality_perception = prediction
                return
            if "voice_quality_perception" in result.metric_evidence:
                return
            status = "missing"
    result.metric_evidence["voice_quality_perception"] = MetricEvidence(
        **stage2("perception_status", status=status)
    )
    if status in ("invalid", "failed"):
        result.measurement_warnings.append(VOICE_QUALITY_PERCEPTION_FAILED_WARNING)
