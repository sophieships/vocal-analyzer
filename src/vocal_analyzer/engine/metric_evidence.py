"""Per-metric evidence: the confidence level and reason codes of each metric family.

The reason codes encode the recording conditions that
:mod:`vocal_analyzer.engine.measurement_warnings` describes in prose, as short
tokens the interfaces map to their own text.
"""

from __future__ import annotations

from vocal_analyzer.engine.analysis_types import SibilantAnalysisMethod
from vocal_analyzer.engine.saved_stage2 import stage2
from vocal_analyzer.engine.sibilant_stage import WordGatedReason
from vocal_analyzer.engine.voice_quality_correction import HarmonicSkipReason
from vocal_analyzer.models.results import (
    AnalysisResult,
    F0TiltCoherence,
    MetricEvidence,
)


def flag_low_bandwidth(result: AnalysisResult) -> bool:
    """A low-pass channel can bias both formant spacing and spectral scale."""
    updates = stage2(
        "channel",
        sample_rate_hz=result.audio_info.sample_rate,
        bandwidth=result.audio_info.effective_bandwidth_hz,
        resonance=result.metric_evidence.get("resonance"),
        resonance_scale=result.metric_evidence.get("resonance_scale"),
    )
    if not updates:
        return False
    result.metric_evidence.update({k: MetricEvidence(**v) for k, v in updates.items()})
    return True


def build_metric_evidence(
    *,
    pitch_median_hz: float,
    f1_median_hz: float | None,
    sample_rate_hz: int,
    estimated_snr_db: float | None,
    clipping_fraction: float = 0.0,
    has_voice_quality: bool,
    has_formant_dispersion: bool,
    voice_quality_correction_failed: bool,
    voice_quality_skip_reason: HarmonicSkipReason | None = None,
    voice_quality_ltas_unavailable: bool = False,
    voice_quality_perturbation_unavailable: bool = False,
    sibilant_method: SibilantAnalysisMethod = "energy",
    has_sibilants: bool = False,
    sibilant_segment_count: int | None = None,
    sibilant_result_method: str | None = None,
    sibilant_word_gated_reason: WordGatedReason | None = None,
    coherence: F0TiltCoherence | None = None,
    has_speaker_similarity: bool = False,
    speaker_similarity_reason: str | None = None,
) -> dict[str, MetricEvidence]:
    """Return ordered confidence and caveats from the same rules as measurement warnings."""
    records = stage2(
        "evidence",
        pitch_median_hz=pitch_median_hz,
        f1_median_hz=f1_median_hz,
        sample_rate_hz=sample_rate_hz,
        estimated_snr_db=estimated_snr_db,
        clipping_fraction=clipping_fraction,
        has_voice_quality=has_voice_quality,
        has_formant_dispersion=has_formant_dispersion,
        voice_quality_correction_failed=voice_quality_correction_failed,
        voice_quality_skip_reason=voice_quality_skip_reason,
        voice_quality_ltas_unavailable=voice_quality_ltas_unavailable,
        voice_quality_perturbation_unavailable=voice_quality_perturbation_unavailable,
        sibilant_method=sibilant_method,
        has_sibilants=has_sibilants,
        sibilant_segment_count=sibilant_segment_count,
        sibilant_result_method=sibilant_result_method,
        sibilant_word_gated_reason=sibilant_word_gated_reason,
        coherence=coherence,
        has_speaker_similarity=has_speaker_similarity,
        speaker_similarity_reason=speaker_similarity_reason,
    )
    return {k: MetricEvidence(**v) for k, v in records.items()}
