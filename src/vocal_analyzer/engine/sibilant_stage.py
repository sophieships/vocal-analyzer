"""The sibilant step of an analysis: the three extractors and which one runs.

``word_gated`` prefers phone-aligned segments, falls back to transcript words, and
reports ``transcript_unavailable`` when there are neither.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final, Literal, NamedTuple

import parselmouth

from vocal_analyzer.engine.analysis_types import SibilantAnalysisMethod
from vocal_analyzer.engine.constants import LOW_SAMPLE_RATE_SKIP_HZ
from vocal_analyzer.engine.pitch import VoicedFrameInfo
from vocal_analyzer.engine.sibilants import (
    aggregate_sibilant_segments,
    detect_sibilant_candidate_frames,
    form_sibilant_segments,
)
from vocal_analyzer.models.results import SibilantResult
from vocal_analyzer.models.timeline import PhoneSegment
from vocal_analyzer.models.transcription import TranscriptSegment


def extract_sibilant_moments(
    sound: parselmouth.Sound,
    voiced_info: VoicedFrameInfo,
) -> SibilantResult | None:
    """Return aggregate heuristic sibilant-like fricative moments."""
    segments = form_sibilant_segments(detect_sibilant_candidate_frames(sound, voiced_info))
    return aggregate_sibilant_segments(segments, method="energy")


# When a transcript is available, we raise confidence above the
# heuristic's moderate cap by running the same spectral detector only
# inside words whose orthography suggests an /s/ or /z/ phone. This is
# a cheaper stand-in for phone-level forced alignment, not a replacement.

_SIBILANT_LETTERS: Final[frozenset[str]] = frozenset("sz")
_PALATAL_DIGRAPH: Final[str] = "sh"

WordGatedReason = Literal[
    "ok",
    "no_sibilant_words",
    "no_sibilant_phones",
    "no_frames_detected",
    "no_sibilant_frames_in_phones",
    "transcript_unavailable",
]


class WordGatedSibilantOutcome(NamedTuple):
    """Result plus a reason hint so the analyzer can map to evidence codes."""

    result: SibilantResult | None
    reason: WordGatedReason


def _is_sibilant_word(text: str) -> bool:
    """Return True when *text*'s orthography suggests /s/ or /z/.

    Narrow on purpose: accepts alphabetic words containing ``s`` or ``z``
    and rejects any word containing ``sh`` (conservatively covering
    English /ʃ/, including edge cases like "mishap"). Known false
    positives include words like "measure" (/ʒ/); known false negatives
    include soft ``c`` ("city" → /s/). The word-gated pipeline tolerates
    both because the spectral detector must still agree for a frame to
    contribute.
    """
    cleaned = "".join(ch for ch in text.lower() if ch.isalpha())
    if not cleaned or _PALATAL_DIGRAPH in cleaned:
        return False
    return any(ch in _SIBILANT_LETTERS for ch in cleaned)


def extract_sibilant_moments_word_gated(
    sound: parselmouth.Sound,
    voiced_info: VoicedFrameInfo,
    word_intervals: Sequence[TranscriptSegment],
) -> WordGatedSibilantOutcome:
    """Return sibilant moments computed only within candidate-word windows."""
    windows = [
        (segment.start, segment.end)
        for segment in word_intervals
        if segment.end > segment.start and _is_sibilant_word(segment.text)
    ]
    if not windows:
        return WordGatedSibilantOutcome(None, "no_sibilant_words")

    candidates = detect_sibilant_candidate_frames(sound, voiced_info)
    in_window = [
        frame
        for frame in candidates
        if any(start <= frame.center_time <= end for start, end in windows)
    ]
    segments = form_sibilant_segments(in_window)
    result = aggregate_sibilant_segments(segments, method="word_gated")
    if result is None:
        return WordGatedSibilantOutcome(None, "no_frames_detected")
    return WordGatedSibilantOutcome(result, "ok")


_SIBILANT_PHONE_LABELS: Final[frozenset[str]] = frozenset({"s", "z"})


def _is_sibilant_phone(label: str) -> bool:
    normalized = "".join(ch for ch in label.lower() if ch.isalpha())
    return normalized in _SIBILANT_PHONE_LABELS


def extract_sibilant_moments_phone_gated(
    sound: parselmouth.Sound,
    voiced_info: VoicedFrameInfo,
    phone_intervals: Sequence[PhoneSegment],
) -> WordGatedSibilantOutcome:
    """Return sibilant moments computed only within aligned /s z/ phones."""
    windows = [
        (segment.start, segment.end)
        for segment in phone_intervals
        if segment.end > segment.start and _is_sibilant_phone(segment.label)
    ]
    if not windows:
        return WordGatedSibilantOutcome(None, "no_sibilant_phones")

    candidates = detect_sibilant_candidate_frames(sound, voiced_info)
    in_window = [
        frame
        for frame in candidates
        if any(start <= frame.center_time <= end for start, end in windows)
    ]
    segments = form_sibilant_segments(in_window)
    result = aggregate_sibilant_segments(segments, method="phone_gated")
    if result is None:
        return WordGatedSibilantOutcome(None, "no_sibilant_frames_in_phones")
    return WordGatedSibilantOutcome(result, "ok")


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
