"""Per-word formant extraction using transcript timestamps.

Given a transcript with word-level timing, this module extracts formant
values within each word's time window. This yields per-word resonance data
in addition to the whole-recording formant baseline.
"""

from __future__ import annotations

import math

import numpy as np
import parselmouth

from vocal_analyzer.engine.formant_analysis import prepare_formant_analysis
from vocal_analyzer.engine.voicing import (
    DEFAULT_VOICING_TOLERANCE_S,
    is_near_voiced_time,
)
from vocal_analyzer.models.transcription import TranscriptSegment, VowelFormant


def _validate_voiced_times(voiced_times: np.ndarray) -> None:
    """Reject voiced_times shapes that would silently corrupt gating.

    Validation lives at the engine boundary, not inside the per-frame
    ``is_near_voiced_time`` call, so the cost is paid once per analysis
    instead of once per sample.
    """
    if voiced_times is None:
        raise TypeError(
            "voiced_times is required and must be a sorted 1-D ndarray. "
            "Passing None would silently disable voicing gating and "
            "reintroduce the bug PR #82 fixed. If you reached this from a "
            "rehydrated AnalysisResult, the voiced_times sidecar was "
            "intentionally dropped during serialization (see "
            "models/results.py) — recompute it from the audio."
        )
    if voiced_times.ndim != 1:
        raise ValueError(
            f"voiced_times must be 1-D; got ndim={voiced_times.ndim}"
        )
    if len(voiced_times) > 1 and not np.all(np.diff(voiced_times) >= 0):
        raise ValueError(
            "voiced_times must be sorted ascending; np.searchsorted will "
            "produce wrong indices on unsorted input."
        )


def extract_segment_formants(
    sound: parselmouth.Sound,
    segments: list[TranscriptSegment],
    voiced_times: np.ndarray,
    max_formant: float | None = None,
    pitch_median_hz: float | None = None,
    formant_obj: parselmouth.Formant | None = None,
    max_number_of_formants: int = 5,
    time_step: float = 0.01,
    voicing_tolerance_s: float = DEFAULT_VOICING_TOLERANCE_S,
) -> list[VowelFormant]:
    """Extract median F1/F2/F3 within each transcript segment's time window.

    For each word in the transcript, sample formant values at regular
    intervals between the word's start and end timestamps, gated to
    timestamps within ``voicing_tolerance_s`` of a voiced frame. This gives
    per-word resonance data that reflects only true phonation, not LPC
    artifacts in unvoiced regions.

    Args:
        sound: The audio to analyze.
        segments: Word-level transcript segments with timestamps.
        voiced_times: Sorted 1-D array of voiced-frame timestamps from the
            pitch tracker. **Required** — passing ``None`` is rejected
            because it would silently disable gating and reintroduce the
            ungated-formant bug fixed in PR #82. If a future caller has
            no voicing data, that's a bug in the caller, not a fallback.
            Pass ``np.array([])`` only to mean "no voiced frames in this
            recording" (every segment will become a placeholder row).
        max_formant: Optional manual maximum formant override.
        pitch_median_hz: Median F0 used for automatic ceiling selection.
        formant_obj: Optional precomputed Burg formant object to reuse.
        max_number_of_formants: Number of formants to track.
        time_step: Sampling interval in seconds within each segment.
        voicing_tolerance_s: Window in seconds around each voiced frame
            within which a sample counts as voiced.
    """
    _validate_voiced_times(voiced_times)

    if not segments:
        return []

    if formant_obj is None:
        analysis = prepare_formant_analysis(
            sound,
            pitch_median_hz=pitch_median_hz,
            max_formant=max_formant,
            max_number_of_formants=max_number_of_formants,
            optimize_ceiling=False,
        )
        formant_obj = analysis.formant

    results: list[VowelFormant] = []
    sound_duration = sound.get_total_duration()

    for seg in segments:
        if seg.end <= seg.start:
            continue

        f1_values: list[float] = []
        f2_values: list[float] = []
        f3_values: list[float] = []

        start = max(seg.start, 0.0)
        end = min(seg.end, sound_duration)
        if end <= start:
            continue

        t = start
        while t <= end:
            if not is_near_voiced_time(
                t,
                voiced_times,
                tolerance_s=voicing_tolerance_s,
            ):
                t += time_step
                continue

            f1 = formant_obj.get_value_at_time(1, t)
            f2 = formant_obj.get_value_at_time(2, t)
            f3 = formant_obj.get_value_at_time(3, t)

            if not math.isnan(f1):
                f1_values.append(f1)
            if not math.isnan(f2):
                f2_values.append(f2)
            if not math.isnan(f3):
                f3_values.append(f3)

            t += time_step

        num_frames = max(len(f1_values), len(f2_values), len(f3_values))
        if num_frames == 0:
            continue

        results.append(
            VowelFormant(
                segment=seg,
                f1_median=round(float(np.median(f1_values)), 1) if f1_values else None,
                f2_median=round(float(np.median(f2_values)), 1) if f2_values else None,
                f3_median=round(float(np.median(f3_values)), 1) if f3_values else None,
                num_frames=num_frames,
            )
        )

    return results
