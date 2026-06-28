"""Vowel segment detection and classification.

Detects individual vowel segments within a recording using a multi-signal
approach combining intensity peaks, voicing confirmation, and formant
stability filtering. Segments are then classified into vowel classes
based on their F1/F2 position in vowel space.

This enables per-vowel formant analysis rather than whole-recording averages,
significantly improving the accuracy of resonance feedback.

References:
- Peterson & Barney (1952): canonical vowel formant data
- Hillenbrand et al. (1995): updated American English vowel formants
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Mapping
from typing import TypedDict, cast

import numpy as np
import parselmouth

from vocal_analyzer.engine.pitch import VoicedFrameInfo
from vocal_analyzer.models.results import (
    VALID_VOWEL_CLASS_NAMES,
    VowelClassName,
    VowelClassSummary,
    VowelSegment,
)
from vocal_analyzer.models.timeline import AlignedVowelSegment


class _VowelClassSpec(TypedDict):
    f1_center: float
    f2_center: float
    label: str


# --- Approximate vowel space cluster centers inspired by Hillenbrand et al. (1995) ---
# English-inspired heuristic: the class centres below reflect American
# English vowel space averages and are used for grouping detected segments
# into broad classes, not for clinical assessment. Speakers of other
# languages (or dialects with markedly different vowel inventories) may be
# grouped into these labels imperfectly; downstream renderers surface the
# per-vowel aggregate as descriptive-only for that reason. Gender-neutral
# midpoints are used because this is a classification heuristic, not a
# perception-range comparison.
VOWEL_CLASSES: dict[VowelClassName, _VowelClassSpec] = {
    "close-front": {"f1_center": 360, "f2_center": 2500, "label": "close-front (ee, ih)"},
    "mid-front": {"f1_center": 530, "f2_center": 2050, "label": "mid-front (eh, ay)"},
    "open": {"f1_center": 720, "f2_center": 1250, "label": "open (ah, aa)"},
    "mid-back": {"f1_center": 470, "f2_center": 1000, "label": "mid-back (aw, oh)"},
    "close-back": {"f1_center": 380, "f2_center": 950, "label": "close-back (oo, uh)"},
    "mid-central": {"f1_center": 580, "f2_center": 1400, "label": "mid-central (uh, er)"},
}


def vowel_class_label(vowel_class: str) -> str:
    """Return the human-readable label for a vowel class, or the code itself.

    Accepts a plain ``str`` (the value carried on summaries/segments) and falls
    back to the raw code for any class not in :data:`VOWEL_CLASSES`, so renderers
    never need to know the ``VowelClassName`` literal set.
    """
    # VOWEL_CLASSES is keyed by the VowelClassName literal; viewing it as a
    # str-keyed mapping lets a plain-str lookup type-check without narrowing.
    specs = cast("Mapping[str, _VowelClassSpec]", VOWEL_CLASSES)
    spec = specs.get(vowel_class)
    return spec["label"] if spec is not None else vowel_class


MIN_SEGMENT_DURATION = 0.03  # 30ms — short vowels can be this brief
MIN_STABLE_FRAMES = 3
MAX_FORMANT_CV = 0.15  # 15% coefficient of variation for "stable" segments
REJECTION_CV = 0.30  # segments above this CV are rejected entirely
logger = logging.getLogger(__name__)


def detect_vowel_segments(
    sound: parselmouth.Sound,
    voiced_info: VoicedFrameInfo,
    formant: parselmouth.Formant | None = None,
    max_formant: float = 5500.0,
    max_number_of_formants: int = 5,
) -> list[VowelSegment]:
    """Detect and analyze individual vowel segments in a recording.

    Pipeline:
    1. Find intensity peaks (vowel nucleus candidates)
    2. Confirm voicing at each candidate
    3. Expand each nucleus into a segment (contiguous voiced + high-energy region)
    4. Check formant stability within each segment
    5. Extract per-segment F1/F2/F3 from the stable center
    6. Classify each segment by vowel class
    7. Merge overlapping or adjacent segments of the same vowel class

    Args:
        sound: The audio to analyze.
        voiced_info: Voiced frame timestamps from pitch extraction.
        formant: Optional precomputed Burg formant object to reuse.
        max_formant: Maximum formant frequency for Burg analysis when
            building a local Burg object.
        max_number_of_formants: Number of formants to track when building
            a local Burg object.

    Returns:
        List of detected VowelSegment objects, sorted by start time.
    """
    if len(voiced_info.voiced_times) == 0:
        return []

    intensity = sound.to_intensity(minimum_pitch=75.0)
    if formant is None:
        formant = sound.to_formant_burg(
            maximum_formant=max_formant,
            max_number_of_formants=max_number_of_formants,
        )

    nuclei = _find_intensity_peaks(intensity, sound)
    if not nuclei:
        return []

    # Build a fast lookup set for voiced times (10ms resolution)
    time_step = 0.01
    voiced_set = {round(t / time_step) for t in voiced_info.voiced_times}

    def is_voiced(t: float) -> bool:
        return round(t / time_step) in voiced_set

    segments = []
    for nucleus_time in nuclei:
        if not is_voiced(nucleus_time):
            continue
        segment = _expand_and_validate_segment(
            nucleus_time,
            intensity,
            formant,
            is_voiced,
            sound,
        )
        if segment is not None:
            segments.append(segment)

    return _merge_overlapping(segments)


def measure_aligned_vowel_segments(
    aligned_segments: list[AlignedVowelSegment],
    voiced_info: VoicedFrameInfo,
    formant: parselmouth.Formant,
    *,
    sound_duration: float,
) -> list[VowelSegment]:
    """Measure formants inside externally aligned vowel intervals."""
    if len(voiced_info.voiced_times) == 0 or not aligned_segments:
        return []

    time_step = 0.005
    voiced_set = {round(t / 0.01) for t in voiced_info.voiced_times}

    def is_voiced(t: float) -> bool:
        return round(t / 0.01) in voiced_set

    measured: list[VowelSegment] = []
    for segment in aligned_segments:
        start = max(segment.start, 0.0)
        end = min(segment.end, sound_duration)
        if end <= start or end - start < MIN_SEGMENT_DURATION:
            continue
        measured_segment = _measure_aligned_vowel_segment(
            segment,
            start,
            end,
            formant,
            is_voiced,
            time_step=time_step,
        )
        if measured_segment is not None:
            measured.append(measured_segment)
    return _merge_overlapping(measured)


def _measure_aligned_vowel_segment(
    aligned_segment: AlignedVowelSegment,
    start: float,
    end: float,
    formant: parselmouth.Formant,
    is_voiced: Callable[[float], bool],
    *,
    time_step: float,
) -> VowelSegment | None:
    sample_times = np.arange(start, end, time_step)
    if len(sample_times) < MIN_STABLE_FRAMES:
        return None

    f1_vals, f2_vals, f3_vals = [], [], []
    for t in sample_times:
        if not is_voiced(float(t)):
            continue
        f1 = formant.get_value_at_time(1, float(t))
        f2 = formant.get_value_at_time(2, float(t))
        f3 = formant.get_value_at_time(3, float(t))
        if not math.isnan(f1) and not math.isnan(f2):
            f1_vals.append(f1)
            f2_vals.append(f2)
            if not math.isnan(f3):
                f3_vals.append(f3)

    if len(f1_vals) < MIN_STABLE_FRAMES:
        return None

    f1_arr = np.array(f1_vals)
    f2_arr = np.array(f2_vals)
    f1_cv = float(np.std(f1_arr) / np.mean(f1_arr)) if np.mean(f1_arr) > 0 else 1.0
    f2_cv = float(np.std(f2_arr) / np.mean(f2_arr)) if np.mean(f2_arr) > 0 else 1.0
    avg_cv = (f1_cv + f2_cv) / 2
    if avg_cv > REJECTION_CV:
        return None

    stability = max(0.0, min(1.0, 1.0 - avg_cv / MAX_FORMANT_CV))
    trim = max(1, len(f1_arr) // 5)
    center_f1 = f1_arr[trim:-trim] if len(f1_arr) > 2 * trim else f1_arr
    center_f2 = f2_arr[trim:-trim] if len(f2_arr) > 2 * trim else f2_arr
    f1_median = round(float(np.median(center_f1)), 1)
    f2_median = round(float(np.median(center_f2)), 1)
    f3_median = None
    if f3_vals:
        f3_arr = np.array(f3_vals)
        f3_trim = max(1, len(f3_arr) // 5)
        center_f3 = f3_arr[f3_trim:-f3_trim] if len(f3_arr) > 2 * f3_trim else f3_arr
        f3_median = round(float(np.median(center_f3)), 1)
    vowel_class = (
        aligned_segment.vowel_class
        if aligned_segment.vowel_class in VALID_VOWEL_CLASS_NAMES
        else _classify_vowel(f1_median, f2_median)
    )

    return VowelSegment(
        start_time=round(start, 4),
        end_time=round(end, 4),
        duration=round(end - start, 4),
        f1=f1_median,
        f2=f2_median,
        f3=f3_median,
        stability_score=round(stability, 3),
        vowel_class=vowel_class,
    )


def _find_intensity_peaks(
    intensity: parselmouth.Intensity,
    sound: parselmouth.Sound,
) -> list[float]:
    """Find local intensity peaks that likely correspond to vowel nuclei."""
    duration = sound.get_total_duration()
    step = 0.01
    start_time = intensity.get_time_from_frame_number(1)
    times = np.arange(start_time, duration - step, step)

    if len(times) < 3:
        return []

    values = np.array([intensity.get_value(t) for t in times])
    valid_mask = ~np.isnan(values)
    if not np.any(valid_mask):
        return []

    min_valid = np.nanmin(values)
    values = np.where(valid_mask, values, min_valid)

    # Adaptive threshold: mean + 0.3 * std selects louder portions
    threshold = np.mean(values[valid_mask]) + 0.3 * np.std(values[valid_mask])

    peaks = []
    min_spacing = 0.05  # 50ms minimum between peaks
    last_peak_time = -1.0

    for i in range(1, len(values) - 1):
        if values[i] > threshold and values[i] >= values[i - 1] and values[i] >= values[i + 1]:
            t = float(times[i])
            if t - last_peak_time >= min_spacing:
                peaks.append(t)
                last_peak_time = t

    return peaks


def _expand_and_validate_segment(
    nucleus_time: float,
    intensity: parselmouth.Intensity,
    formant: parselmouth.Formant,
    is_voiced: Callable[[float], bool],
    sound: parselmouth.Sound,
) -> VowelSegment | None:
    """Expand a vowel nucleus into a segment and validate formant stability."""
    step = 0.005  # 5ms expansion steps
    duration = sound.get_total_duration()

    nucleus_intensity = intensity.get_value(nucleus_time)
    if math.isnan(nucleus_intensity):
        return None

    # Expand while intensity stays within 6 dB of nucleus and region is voiced
    local_threshold = nucleus_intensity - 6.0

    start = nucleus_time
    while start - step > 0:
        t = start - step
        val = intensity.get_value(t)
        if math.isnan(val) or val < local_threshold or not is_voiced(t):
            break
        start = t

    end = nucleus_time
    while end + step < duration:
        t = end + step
        val = intensity.get_value(t)
        if math.isnan(val) or val < local_threshold or not is_voiced(t):
            break
        end = t

    seg_duration = end - start
    if seg_duration < MIN_SEGMENT_DURATION:
        return None

    # Sample formants within the segment
    sample_times = np.arange(start, end, 0.005)
    if len(sample_times) < MIN_STABLE_FRAMES:
        return None

    f1_vals, f2_vals, f3_vals = [], [], []
    for t in sample_times:
        f1 = formant.get_value_at_time(1, float(t))
        f2 = formant.get_value_at_time(2, float(t))
        f3 = formant.get_value_at_time(3, float(t))
        if not math.isnan(f1) and not math.isnan(f2):
            f1_vals.append(f1)
            f2_vals.append(f2)
            if not math.isnan(f3):
                f3_vals.append(f3)

    if len(f1_vals) < MIN_STABLE_FRAMES:
        return None

    f1_arr = np.array(f1_vals)
    f2_arr = np.array(f2_vals)

    # Coefficient of variation for formant stability
    f1_cv = float(np.std(f1_arr) / np.mean(f1_arr)) if np.mean(f1_arr) > 0 else 1.0
    f2_cv = float(np.std(f2_arr) / np.mean(f2_arr)) if np.mean(f2_arr) > 0 else 1.0
    avg_cv = (f1_cv + f2_cv) / 2

    if avg_cv > REJECTION_CV:
        return None

    # Stability score: 1.0 at CV=0, 0.0 at CV=MAX_FORMANT_CV, clamped [0, 1].
    # Segments above MAX_FORMANT_CV but below REJECTION_CV survive with zero weight.
    stability = max(0.0, min(1.0, 1.0 - avg_cv / MAX_FORMANT_CV))

    # Use stable center: trim outer 20% on each side to avoid transitions
    f1_trim = max(1, len(f1_arr) // 5)
    center_f1 = f1_arr[f1_trim:-f1_trim] if len(f1_arr) > 2 * f1_trim else f1_arr
    center_f2 = f2_arr[f1_trim:-f1_trim] if len(f2_arr) > 2 * f1_trim else f2_arr

    center_f3: np.ndarray | None = None
    if f3_vals:
        f3_arr = np.array(f3_vals)
        f3_trim = max(1, len(f3_arr) // 5)
        center_f3 = f3_arr[f3_trim:-f3_trim] if len(f3_arr) > 2 * f3_trim else f3_arr

    f1_median = round(float(np.median(center_f1)), 1)
    f2_median = round(float(np.median(center_f2)), 1)
    f3_median = (
        round(float(np.median(center_f3)), 1)
        if center_f3 is not None and len(center_f3) > 0
        else None
    )

    vowel_class = _classify_vowel(f1_median, f2_median)

    return VowelSegment(
        start_time=round(start, 4),
        end_time=round(end, 4),
        duration=round(seg_duration, 4),
        f1=f1_median,
        f2=f2_median,
        f3=f3_median,
        stability_score=round(stability, 3),
        vowel_class=vowel_class,
    )


def _classify_vowel(f1: float, f2: float) -> VowelClassName:
    """Classify a vowel segment by its F1/F2 position in vowel space.

    Uses normalized Euclidean distance to the nearest vowel class center.
    """
    best_class: VowelClassName = "mid-central"
    best_dist = float("inf")

    # Normalize: F1 range ~250-900, F2 range ~800-2800
    f1_range = 650.0
    f2_range = 2000.0

    for cls_name, cls_data in VOWEL_CLASSES.items():
        f1_diff = (f1 - cls_data["f1_center"]) / f1_range
        f2_diff = (f2 - cls_data["f2_center"]) / f2_range
        dist = math.sqrt(f1_diff**2 + f2_diff**2)
        if dist < best_dist:
            best_dist = dist
            best_class = cls_name

    return best_class


def _merge_overlapping(segments: list[VowelSegment]) -> list[VowelSegment]:
    """Merge overlapping or adjacent segments with the same vowel class."""
    if len(segments) <= 1:
        return segments

    ordered_segments = sorted(segments, key=lambda s: s.start_time)
    merged = [ordered_segments[0]]

    for seg in ordered_segments[1:]:
        prev = merged[-1]
        if seg.start_time <= prev.end_time + 0.01 and seg.vowel_class == prev.vowel_class:
            # Keep formant values from the higher-stability segment
            better = seg if seg.stability_score >= prev.stability_score else prev
            new_end = max(prev.end_time, seg.end_time)
            overlap = max(0.0, prev.end_time - seg.start_time)
            merged_duration = round(prev.duration + seg.duration - overlap, 4)
            merged[-1] = VowelSegment(
                start_time=prev.start_time,
                end_time=new_end,
                duration=merged_duration,
                f1=better.f1,
                f2=better.f2,
                f3=better.f3,
                stability_score=better.stability_score,
                vowel_class=better.vowel_class,
            )
        else:
            merged.append(seg)

    return merged


def summarize_by_vowel_class(
    segments: list[VowelSegment],
) -> list[VowelClassSummary]:
    """Aggregate segment data by vowel class.

    Groups segments by their vowel_class and computes median F1/F2/F3
    per class.
    """
    if not segments:
        return []

    groups: dict[VowelClassName, list[VowelSegment]] = {}
    for seg in segments:
        groups.setdefault(seg.vowel_class, []).append(seg)

    summaries = []
    for cls_name, segs in sorted(groups.items()):
        f1_values = np.array([s.f1 for s in segs])
        f2_values = np.array([s.f2 for s in segs])
        f3_values = np.array([s.f3 for s in segs if s.f3 is not None])

        f1_med = round(float(np.median(f1_values)), 1)
        f2_med = round(float(np.median(f2_values)), 1)
        f3_med = round(float(np.median(f3_values)), 1) if len(f3_values) > 0 else None

        summaries.append(
            VowelClassSummary(
                vowel_class=cls_name,
                count=len(segs),
                f1_median=f1_med,
                f2_median=f2_med,
                f3_median=f3_med,
                f1_std=round(float(np.std(f1_values)), 1),
                f2_std=round(float(np.std(f2_values)), 1),
            )
        )

    return summaries


def compute_weighted_formants(
    segments: list[VowelSegment],
) -> tuple[float, float, float | None]:
    """Compute stability-weighted average formants across all segments.

    Segments with higher stability scores and longer durations contribute
    more to the final values. Falls back to simple median if all weights
    are zero. Returns (0.0, 0.0, None) when no segments are available.

    Returns:
        Tuple of (f1_weighted, f2_weighted, f3_weighted_or_none).
    """
    if not segments:
        return 0.0, 0.0, None

    weights = np.array([s.stability_score * s.duration for s in segments])
    total_weight = float(np.sum(weights))

    if total_weight == 0:
        logger.warning(
            "Per-vowel formant analysis falling back to unweighted medians: all segment "
            "weights were zero."
        )
        f1s = [s.f1 for s in segments]
        f2s = [s.f2 for s in segments]
        f3s = [s.f3 for s in segments if s.f3 is not None]
        return (
            round(float(np.median(f1s)), 1),
            round(float(np.median(f2s)), 1),
            round(float(np.median(f3s)), 1) if f3s else None,
        )

    f1_weighted = round(
        float(sum(s.f1 * w for s, w in zip(segments, weights, strict=True)) / total_weight),
        1,
    )
    f2_weighted = round(
        float(sum(s.f2 * w for s, w in zip(segments, weights, strict=True)) / total_weight),
        1,
    )

    f3_pairs = [(s, w) for s, w in zip(segments, weights, strict=True) if s.f3 is not None]
    if f3_pairs:
        f3_total_w = sum(w for _, w in f3_pairs)
        f3_weighted = (
            round(
                float(sum(s.f3 * w for s, w in f3_pairs) / f3_total_w),
                1,
            )
            if f3_total_w > 0
            else None
        )
    else:
        f3_weighted = None

    return f1_weighted, f2_weighted, f3_weighted
