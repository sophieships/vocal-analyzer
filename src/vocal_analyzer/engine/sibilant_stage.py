"""The sibilant step of an analysis: which extractor runs for the configured method.

``word_gated`` prefers phone-aligned segments, falls back to transcript words, and
reports ``transcript_unavailable`` when there are neither.
"""

from __future__ import annotations

import parselmouth

from vocal_analyzer.engine.analysis_types import SibilantAnalysisMethod
from vocal_analyzer.engine.constants import LOW_SAMPLE_RATE_SKIP_HZ
from vocal_analyzer.engine.pitch import VoicedFrameInfo
from vocal_analyzer.engine.sibilants import (
    WordGatedReason,
    extract_sibilant_moments,
    extract_sibilant_moments_phone_gated,
    extract_sibilant_moments_word_gated,
)
from vocal_analyzer.models.results import SibilantResult
from vocal_analyzer.models.timeline import PhoneSegment
from vocal_analyzer.models.transcription import TranscriptSegment


def select_sibilants(
    sound: parselmouth.Sound,
    voiced_info: VoicedFrameInfo,
    *,
    method: SibilantAnalysisMethod,
    sample_rate_hz: int,
    transcript_segments: list[TranscriptSegment] | None,
    aligned_phone_segments: list[PhoneSegment] | None,
) -> tuple[SibilantResult | None, WordGatedReason | None]:
    """Return the sibilant result and, for ``word_gated``, the gating reason."""
    sibilants = None
    sibilant_word_gated_reason: WordGatedReason | None = None
    if sample_rate_hz >= LOW_SAMPLE_RATE_SKIP_HZ:
        if method == "energy":
            sibilants = extract_sibilant_moments(sound, voiced_info)
        elif method == "word_gated":
            if aligned_phone_segments:
                outcome = extract_sibilant_moments_phone_gated(
                    sound,
                    voiced_info,
                    aligned_phone_segments,
                )
                sibilants = outcome.result
                sibilant_word_gated_reason = outcome.reason
            elif transcript_segments is None:
                sibilant_word_gated_reason = "transcript_unavailable"
            else:
                outcome = extract_sibilant_moments_word_gated(
                    sound,
                    voiced_info,
                    transcript_segments,
                )
                sibilants = outcome.result
                sibilant_word_gated_reason = outcome.reason
    return sibilants, sibilant_word_gated_reason
