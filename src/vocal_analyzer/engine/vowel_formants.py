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
    _is_near_voiced_time,
)
from vocal_analyzer.models.transcription import TranscriptSegment, VowelFormant


def extract_segment_formants(
    sound: parselmouth.Sound,
    segments: list[TranscriptSegment],
    max_formant: float | None = None,
    pitch_median_hz: float | None = None,
    formant_obj: parselmouth.Formant | None = None,
    max_number_of_formants: int = 5,
    time_step: float = 0.01,
    voiced_times: np.ndarray | None = None,
    voicing_tolerance_s: float = DEFAULT_VOICING_TOLERANCE_S,
) -> list[VowelFormant]:
    """Extract median F1/F2/F3 within each transcript segment's time window.

    For each word in the transcript, sample formant values at regular
    intervals between the word's start and end timestamps. This gives
    per-word resonance data that can reveal how formants shift across
    different speech contexts.

    Args:
        sound: The audio to analyze.
        segments: Word-level transcript segments with timestamps.
        max_formant: Optional manual maximum formant override.
        pitch_median_hz: Median F0 used for automatic ceiling selection.
        formant_obj: Optional precomputed Burg formant object to reuse.
        max_number_of_formants: Number of formants to track.
        time_step: Sampling interval in seconds within each segment.
    """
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
            if voiced_times is not None and not _is_near_voiced_time(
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
