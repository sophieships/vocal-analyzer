"""Formant frequency extraction (F1, F2, F3) with vowel segmentation.

Provides both whole-recording median formants (backward compatible) and
per-vowel-segment formant analysis. When segmentation is enabled, formant
values are computed from detected vowel nuclei with stability weighting,
producing more accurate resonance measurements.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from typing import Literal

import numpy as np
import parselmouth

from vocal_analyzer.engine.formant_analysis import (
    PreparedFormantAnalysis,
    prepare_formant_analysis,
)
from vocal_analyzer.engine.pitch import VoicedFrameInfo
from vocal_analyzer.engine.vowel_segments import (
    compute_weighted_formants,
    detect_vowel_segments,
    summarize_by_vowel_class,
)
from vocal_analyzer.models.results import (
    FormantAggregate,
    FormantResult,
    PerVowelFormantAnalysis,
    WholeRecordingFormantAnalysis,
)

FormantAnalysisMode = Literal["whole", "per_vowel", "both"]
logger = logging.getLogger(__name__)


def extract_formants(
    sound: parselmouth.Sound,
    voiced_info: VoicedFrameInfo,
    pitch_median_hz: float | None = None,
    max_formant: float | None = None,
    max_number_of_formants: int = 5,
    mode: FormantAnalysisMode = "both",
    classify_f2: Callable[[float], str] | None = None,
) -> FormantResult:
    """Extract formants using whole-recording, per-vowel, or both modes.

    Whole-recording analysis preserves the historical voiced-frame median
    algorithm. Per-vowel analysis detects vowel nuclei and computes a
    stability-weighted aggregate across detected segments.

    Args:
        sound: The audio to analyze.
        voiced_info: Voiced frame timestamps from pitch extraction.
        pitch_median_hz: Median F0 used for automatic ceiling selection.
        max_formant: Optional manual maximum formant override.
        max_number_of_formants: Number of formants to track.
        mode: Which formant analysis mode to run.
        classify_f2: Optional callable for classifying F2 values into gender
            perception categories. Passed through to vowel class summarization.
    """
    if mode not in ("whole", "per_vowel", "both"):
        raise ValueError(f"Unsupported formant mode: {mode}")

    analysis = prepare_formant_analysis(
        sound,
        pitch_median_hz=pitch_median_hz,
        max_formant=max_formant,
        max_number_of_formants=max_number_of_formants,
    )

    whole_recording = None
    if mode in ("whole", "both"):
        whole_recording = extract_whole_recording_formants(
            voiced_info,
            analysis=analysis,
        )

    per_vowel = None
    if mode in ("per_vowel", "both"):
        per_vowel = extract_per_vowel_formants(
            sound,
            voiced_info,
            analysis=analysis,
            classify_f2=classify_f2,
        )

    return FormantResult(
        whole_recording=whole_recording,
        per_vowel=per_vowel,
    )


def extract_whole_recording_formants(
    voiced_info: VoicedFrameInfo,
    *,
    analysis: PreparedFormantAnalysis,
) -> WholeRecordingFormantAnalysis:
    """Extract median F1, F2, F3 over all voiced frames (original algorithm).

    Used for compatibility, benchmarking continuity, and comparison with
    the segmented per-vowel analysis.
    """
    if len(voiced_info.voiced_times) == 0:
        return WholeRecordingFormantAnalysis(
            f1_median=0.0,
            f2_median=0.0,
            f3_median=0.0,
            num_voiced_frames=0,
            formant_ceiling_hz=analysis.formant_ceiling_hz,
        )

    formant = analysis.formant

    f1_values = []
    f2_values = []
    f3_values = []
    f4_values = []

    for t in voiced_info.voiced_times:
        f1 = formant.get_value_at_time(1, t)
        f2 = formant.get_value_at_time(2, t)
        f3 = formant.get_value_at_time(3, t)
        f4 = formant.get_value_at_time(4, t)

        if not math.isnan(f1):
            f1_values.append(f1)
        if not math.isnan(f2):
            f2_values.append(f2)
        if not math.isnan(f3):
            f3_values.append(f3)
        if not math.isnan(f4):
            f4_values.append(f4)

    return WholeRecordingFormantAnalysis(
        f1_median=round(float(np.median(f1_values)), 1) if f1_values else 0.0,
        f2_median=round(float(np.median(f2_values)), 1) if f2_values else 0.0,
        f3_median=round(float(np.median(f3_values)), 1) if f3_values else 0.0,
        num_voiced_frames=len(voiced_info.voiced_times),
        f4_median=round(float(np.median(f4_values)), 1) if f4_values else None,
        formant_ceiling_hz=analysis.formant_ceiling_hz,
    )


def extract_per_vowel_formants(
    sound: parselmouth.Sound,
    voiced_info: VoicedFrameInfo,
    *,
    analysis: PreparedFormantAnalysis,
    classify_f2: Callable[[float], str] | None = None,
) -> PerVowelFormantAnalysis | None:
    """Extract stability-weighted formants from detected vowel segments."""
    if len(voiced_info.voiced_times) == 0:
        return None

    try:
        segments = detect_vowel_segments(
            sound,
            voiced_info,
            formant=analysis.formant,
        )
    except parselmouth.PraatError as exc:
        logger.warning("Per-vowel formant analysis unavailable: %s", exc)
        return None
    if not segments:
        logger.info("Per-vowel formant analysis found no usable vowel segments.")
        return None

    f1_weighted, f2_weighted, f3_weighted = compute_weighted_formants(segments)
    summaries = summarize_by_vowel_class(segments, classify_f2=classify_f2)
    return PerVowelFormantAnalysis(
        aggregate=FormantAggregate(
            f1_median=f1_weighted,
            f2_median=f2_weighted,
            f3_median=f3_weighted,
        ),
        vowel_segments=segments,
        vowel_summaries=summaries,
    )
