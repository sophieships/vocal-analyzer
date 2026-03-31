"""Formant frequency extraction (F1, F2, F3) with vowel segmentation.

Provides both whole-recording median formants (backward compatible) and
per-vowel-segment formant analysis. When segmentation is enabled, formant
values are computed from detected vowel nuclei with stability weighting,
producing more accurate resonance measurements.
"""

from __future__ import annotations

import math
from collections.abc import Callable

import numpy as np
import parselmouth

from vocal_analyzer.engine.pitch import VoicedFrameInfo
from vocal_analyzer.engine.vowel_segments import (
    compute_weighted_formants,
    detect_vowel_segments,
    summarize_by_vowel_class,
)
from vocal_analyzer.models.results import FormantResult


def extract_formants(
    sound: parselmouth.Sound,
    voiced_info: VoicedFrameInfo,
    max_formant: float = 5500.0,
    max_number_of_formants: int = 5,
    classify_f2: Callable[[float], str] | None = None,
) -> FormantResult:
    """Extract formants with vowel segmentation.

    Detects individual vowel segments, extracts per-segment formants,
    and computes stability-weighted aggregates. Falls back to whole-recording
    medians if segmentation finds no usable segments.

    Args:
        sound: The audio to analyze.
        voiced_info: Voiced frame timestamps from pitch extraction.
        max_formant: Maximum formant frequency. 5500 Hz for feminine, 5000 for masculine.
        max_number_of_formants: Number of formants to track.
        classify_f2: Optional callable for classifying F2 values into gender
            perception categories. Passed through to vowel class summarization.
    """
    if len(voiced_info.voiced_times) == 0:
        return FormantResult(
            f1_median=0.0,
            f2_median=0.0,
            f3_median=0.0,
            num_voiced_frames=0,
        )

    segments = detect_vowel_segments(
        sound,
        voiced_info,
        max_formant=max_formant,
        max_number_of_formants=max_number_of_formants,
    )

    if segments:
        f1_weighted, f2_weighted, f3_weighted = compute_weighted_formants(segments)
        summaries = summarize_by_vowel_class(segments, classify_f2=classify_f2)
        return FormantResult(
            f1_median=f1_weighted,
            f2_median=f2_weighted,
            f3_median=f3_weighted,
            num_voiced_frames=len(voiced_info.voiced_times),
            vowel_segments=segments,
            vowel_summaries=summaries,
        )

    # Fallback: whole-recording medians (original behavior)
    return _extract_formants_whole_recording(
        sound, voiced_info, max_formant, max_number_of_formants,
    )


def _extract_formants_whole_recording(
    sound: parselmouth.Sound,
    voiced_info: VoicedFrameInfo,
    max_formant: float,
    max_number_of_formants: int,
) -> FormantResult:
    """Extract median F1, F2, F3 over all voiced frames (original algorithm).

    Used as a fallback when vowel segmentation doesn't find usable segments
    (e.g., sustained vowel recordings or very short clips).
    """
    formant = sound.to_formant_burg(
        maximum_formant=max_formant,
        max_number_of_formants=max_number_of_formants,
    )

    f1_values = []
    f2_values = []
    f3_values = []

    for t in voiced_info.voiced_times:
        f1 = formant.get_value_at_time(1, t)
        f2 = formant.get_value_at_time(2, t)
        f3 = formant.get_value_at_time(3, t)

        if not math.isnan(f1):
            f1_values.append(f1)
        if not math.isnan(f2):
            f2_values.append(f2)
        if not math.isnan(f3):
            f3_values.append(f3)

    return FormantResult(
        f1_median=round(float(np.median(f1_values)), 1) if f1_values else 0.0,
        f2_median=round(float(np.median(f2_values)), 1) if f2_values else 0.0,
        f3_median=round(float(np.median(f3_values)), 1) if f3_values else 0.0,
        num_voiced_frames=len(voiced_info.voiced_times),
    )
