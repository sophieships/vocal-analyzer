"""The voice-quality measure a result features, shared by the metric registry and the summary.

Depending on the recording, the featured voice-quality value is H1*-A3*,
corrected H1*-H2*, residual H1* or raw H1-H2. The metric registry labels it for
the dashboard and reports, and the plain-English summary names it in prose; both
read the choice from here.
"""

from __future__ import annotations

from vocal_analyzer.models.acoustics import HIGH_F0_SUPPRESSION_HZ
from vocal_analyzer.models.results import AnalysisResult, PreferredMetricName


def active_voice_quality_metric(result: AnalysisResult) -> PreferredMetricName:
    """Return the key of the voice-quality measure the result features."""
    vq = result.voice_quality
    if vq is None:
        return "raw_h1_h2"
    if vq.preferred_metric is not None and vq.preferred_metric != "residual_h1":
        return vq.preferred_metric
    if vq.h1_a3_db is not None:
        return "h1_a3"
    if vq.corrected_h1_h2_db is not None:
        return "corrected_h1_h2"
    return "raw_h1_h2"


def preferred_voice_quality_value(result: AnalysisResult) -> float | None:
    """Return the preferred voice-quality value, or ``None`` when unavailable."""
    vq = result.voice_quality
    if vq is None:
        return None
    return vq.preferred_value()


def median_f0_above_suppression(result: AnalysisResult) -> bool:
    """Return whether median F0 is above ``HIGH_F0_SUPPRESSION_HZ``, where H1-H2
    based measures are less reliable."""
    return result.pitch.median > HIGH_F0_SUPPRESSION_HZ
