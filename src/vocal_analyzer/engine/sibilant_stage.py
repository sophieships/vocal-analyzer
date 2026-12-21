"""The sibilant step of an analysis: the three extractors and which one runs.

``word_gated`` prefers phone-aligned segments, falls back to transcript words, and
reports ``transcript_unavailable`` when there are neither. Each extractor detects on
the 16 kHz sound; given ``source_sound``, the recording at its own rate, its result
also carries the 1-11 kHz moments of the same frames.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal, NamedTuple

import numpy as np
import parselmouth

from vocal_analyzer.engine.analysis_types import SibilantAnalysisMethod
from vocal_analyzer.engine.audio import preprocess_audio
from vocal_analyzer.engine.pitch import VoicedFrameInfo
from vocal_analyzer.engine.saved import core, pcm
from vocal_analyzer.engine.saved_stage2 import stage2
from vocal_analyzer.models.results import SibilantMethodName, SibilantResult
from vocal_analyzer.models.sibilant_moments import SibilantBandMoments
from vocal_analyzer.models.timeline import PhoneSegment
from vocal_analyzer.models.transcription import TranscriptSegment


def _sibilant_result(
    sound: parselmouth.Sound,
    voiced_info: VoicedFrameInfo,
    *,
    method: SibilantMethodName,
    source_sound: parselmouth.Sound | None,
    windows: Sequence[tuple[float, float]] | None = None,
) -> SibilantResult | None:
    samples, rate = pcm(preprocess_audio(sound))
    if rate < 16000:
        return None
    # Only the wide-band pass needs the original PCM. Avoid a second copy into WASM.
    source_rate = round(source_sound.sampling_frequency) if source_sound is not None else rate
    source = (
        pcm(source_sound)[0] if source_sound is not None and source_rate >= 22050 else np.empty(0)
    )
    bands = core.sibilant_batch(
        samples,
        voiced_info.voiced_times - sound.xmin,
        source,
        source_rate,
        np.asarray(windows or (), dtype=float).ravel(),
    )
    standard, wide = bands["standard"], bands["wide"]
    if standard is None:
        return None
    return SibilantResult(
        center_of_gravity_hz=standard["center_of_gravity_hz"],
        spread_hz=standard["spread_hz"],
        skewness=standard["skewness"],
        kurtosis=standard["kurtosis"],
        segment_count=standard["segment_count"],
        total_duration_s=standard["total_duration_s"],
        method=method,
        wide_band=SibilantBandMoments(
            center_of_gravity_hz=wide["center_of_gravity_hz"],
            spread_hz=wide["spread_hz"],
            skewness=wide["skewness"],
            kurtosis=wide["kurtosis"],
            band_low_hz=1000,
            band_high_hz=11000,
        )
        if wide
        else None,
    )


def extract_sibilant_moments(
    sound: parselmouth.Sound,
    voiced_info: VoicedFrameInfo,
    *,
    source_sound: parselmouth.Sound | None = None,
) -> SibilantResult | None:
    """Return aggregate heuristic sibilant-like fricative moments."""
    return _sibilant_result(sound, voiced_info, method="energy", source_sound=source_sound)


# When a transcript is available, we raise confidence above the
# heuristic's moderate cap by running the same spectral detector only
# inside words whose orthography suggests an /s/ or /z/ phone. This is
# a cheaper stand-in for phone-level forced alignment, not a replacement.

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
    return bool(stage2("candidate", label=text))


def extract_sibilant_moments_word_gated(
    sound: parselmouth.Sound,
    voiced_info: VoicedFrameInfo,
    word_intervals: Sequence[TranscriptSegment],
    *,
    source_sound: parselmouth.Sound | None = None,
) -> WordGatedSibilantOutcome:
    """Return sibilant moments computed only within candidate-word windows."""
    windows = [
        (segment.start, segment.end)
        for segment in word_intervals
        if segment.end > segment.start and _is_sibilant_word(segment.text)
    ]
    if not windows:
        return WordGatedSibilantOutcome(None, "no_sibilant_words")

    result = _sibilant_result(
        sound, voiced_info, method="word_gated", source_sound=source_sound, windows=windows
    )
    if result is None:
        return WordGatedSibilantOutcome(None, "no_frames_detected")
    return WordGatedSibilantOutcome(result, "ok")


def _is_sibilant_phone(label: str) -> bool:
    return bool(stage2("candidate", label=label, phone=True))


def extract_sibilant_moments_phone_gated(
    sound: parselmouth.Sound,
    voiced_info: VoicedFrameInfo,
    phone_intervals: Sequence[PhoneSegment],
    *,
    source_sound: parselmouth.Sound | None = None,
) -> WordGatedSibilantOutcome:
    """Return sibilant moments computed only within aligned /s z/ phones."""
    windows = [
        (segment.start, segment.end)
        for segment in phone_intervals
        if segment.end > segment.start and _is_sibilant_phone(segment.label)
    ]
    if not windows:
        return WordGatedSibilantOutcome(None, "no_sibilant_phones")

    result = _sibilant_result(
        sound, voiced_info, method="phone_gated", source_sound=source_sound, windows=windows
    )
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
    source_sound: parselmouth.Sound,
) -> tuple[SibilantResult | None, WordGatedReason | None]:
    """Return the sibilant result and, for ``word_gated``, the gating reason."""
    selected = stage2(
        "sibilants",
        method=method,
        rate=sample_rate_hz,
        phones=bool(aligned_phone_segments),
        transcript=transcript_segments is not None,
    )
    if selected == "energy":
        return extract_sibilant_moments(sound, voiced_info, source_sound=source_sound), None
    if selected == "phone_gated":
        return extract_sibilant_moments_phone_gated(
            sound, voiced_info, aligned_phone_segments or [], source_sound=source_sound
        )
    if selected == "word_gated":
        return extract_sibilant_moments_word_gated(
            sound, voiced_info, transcript_segments or [], source_sound=source_sound
        )
    return None, selected
