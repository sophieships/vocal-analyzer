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
from collections.abc import Callable

import numpy as np
import parselmouth

from vocal_analyzer.engine.formant_analysis import is_formant_within_ceiling
from vocal_analyzer.engine.intensity import IntensityTrack, intensity_track
from vocal_analyzer.engine.pitch import VoicedFrameInfo
from vocal_analyzer.engine.saved import BurgTrack, burg

# The vowel-class center table and label lookup are pure dict data with no
# acoustic dependencies, so they live in the stdlib-only leaf
# ``engine.vowel_labels`` module (lets ``cli/display.py`` render labels without
# importing this parselmouth-backed module). Re-exported here so existing
# importers of ``VOWEL_CLASSES`` / ``vowel_class_label`` keep working.
from vocal_analyzer.engine.vowel_labels import (
    VOWEL_CLASSES as VOWEL_CLASSES,
)
from vocal_analyzer.engine.vowel_labels import (
    _VowelClassSpec as _VowelClassSpec,
)
from vocal_analyzer.engine.vowel_labels import (
    vowel_class_label as vowel_class_label,
)
from vocal_analyzer.models.results import (
    VALID_VOWEL_CLASS_NAMES,
    VowelClassName,
    VowelClassSummary,
    VowelSegment,
)
from vocal_analyzer.models.timeline import AlignedVowelSegment

MIN_SEGMENT_DURATION = 0.03  # 30ms — short vowels can be this brief
MIN_STABLE_FRAMES = 3
MAX_FORMANT_CV = 0.15  # 15% coefficient of variation for "stable" segments
REJECTION_CV = 0.30  # segments above this CV are rejected entirely
logger = logging.getLogger(__name__)


def _voicing_lookup(info: VoicedFrameInfo) -> Callable[[float], bool]:
    times = info.voiced_times
    indices = np.flatnonzero(info.voiced_mask)
    # Divide by frame-index separation so true unvoiced frames do not inflate
    # the pitch step. Half a step covers each voiced frame's own cell only:
    # even one missing pitch frame retains a full unvoiced cell between them.
    step = float(np.median(np.diff(times) / np.diff(indices))) if len(times) > 1 else 0.0
    maximum_gap = step / 2.0

    def is_voiced(time: float) -> bool:
        index = int(np.searchsorted(times, time))
        return any(
            0 <= candidate < len(times)
            and abs(float(times[candidate]) - time) <= maximum_gap + 1e-12
            for candidate in (index - 1, index)
        )

    return is_voiced


def detect_vowel_segments(
    sound: parselmouth.Sound,
    voiced_info: VoicedFrameInfo,
    formant: BurgTrack | None = None,
    max_formant: float = 5500.0,
    max_number_of_formants: int = 5,
    *,
    ceiling_hz: float | None = None,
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
        ceiling_hz: Burg ceiling that produced a precomputed ``formant``, used
            to discard out-of-band readings (see ``is_formant_within_ceiling``).
            Ignored when a local Burg object is built (its ``max_formant``
            ceiling is used); ``None`` with a precomputed ``formant`` means no
            upper guard.

    Returns:
        List of detected VowelSegment objects, sorted by start time.
    """
    if len(voiced_info.voiced_times) == 0:
        return []

    intensity = intensity_track(sound, 75.0)
    if not len(intensity.values_db):
        return []
    if formant is None:
        formant = burg(
            sound,
            maximum_formant=max_formant,
            max_number_of_formants=max_number_of_formants,
        )
        # A locally built object's ceiling is max_formant, so guard against
        # that; a ceiling_hz meant for a reused object does not apply here.
        plausibility_ceiling = max_formant
    else:
        plausibility_ceiling = math.inf if ceiling_hz is None else ceiling_hz

    nuclei = _find_intensity_peaks(intensity, sound)
    if not nuclei:
        return []

    is_voiced = _voicing_lookup(voiced_info)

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
            ceiling_hz=plausibility_ceiling,
        )
        if segment is not None:
            segments.append(segment)

    return _merge_overlapping(segments)


def measure_aligned_vowel_segments(
    aligned_segments: list[AlignedVowelSegment],
    voiced_info: VoicedFrameInfo,
    formant: BurgTrack,
    *,
    sound_duration: float,
    ceiling_hz: float | None = None,
) -> list[VowelSegment]:
    """Measure formants inside externally aligned vowel intervals.

    ``ceiling_hz`` is the Burg ceiling that produced ``formant``; readings
    above it are discarded (see ``is_formant_within_ceiling``). ``None`` means
    no upper guard, for callers that do not track the ceiling.
    """
    if len(voiced_info.voiced_times) == 0 or not aligned_segments:
        return []
    plausibility_ceiling = math.inf if ceiling_hz is None else ceiling_hz

    time_step = 0.005
    is_voiced = _voicing_lookup(voiced_info)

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
            ceiling_hz=plausibility_ceiling,
        )
        if measured_segment is not None:
            measured.append(measured_segment)
    # Adjacent dictionary phones can share a broad vowel class but differ in stress.
    if any(v.stress is not None for v in aligned_segments):
        return measured
    return _merge_overlapping(measured)


def _measure_aligned_vowel_segment(
    aligned_segment: AlignedVowelSegment,
    start: float,
    end: float,
    formant: BurgTrack,
    is_voiced: Callable[[float], bool],
    *,
    time_step: float,
    ceiling_hz: float,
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
        if is_formant_within_ceiling(f1, ceiling_hz) and is_formant_within_ceiling(f2, ceiling_hz):
            f1_vals.append(f1)
            f2_vals.append(f2)
            if is_formant_within_ceiling(f3, ceiling_hz):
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
    intensity: IntensityTrack,
    sound: parselmouth.Sound,
) -> list[float]:
    """Find local intensity peaks that likely correspond to vowel nuclei."""
    duration = sound.get_total_duration()
    step = 0.01
    start_time = intensity.first_time_s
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
    intensity: IntensityTrack,
    formant: BurgTrack,
    is_voiced: Callable[[float], bool],
    sound: parselmouth.Sound,
    *,
    ceiling_hz: float,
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
        if is_formant_within_ceiling(f1, ceiling_hz) and is_formant_within_ceiling(f2, ceiling_hz):
            f1_vals.append(f1)
            f2_vals.append(f2)
            if is_formant_within_ceiling(f3, ceiling_hz):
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
            added = max(0.0, seg.end_time - max(prev.end_time, seg.start_time))
            merged_duration = round(prev.duration + added, 4)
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
    more to the final values. A segment with a non-positive weight is left
    out, so the result stays within the range of the segment values. Falls
    back to simple median if no weight is positive. Returns (0.0, 0.0, None)
    when no segments are available.

    Returns:
        Tuple of (f1_weighted, f2_weighted, f3_weighted_or_none).
    """
    if not segments:
        return 0.0, 0.0, None

    weighted = [
        (s, s.stability_score * s.duration) for s in segments if s.stability_score * s.duration > 0
    ]

    if not weighted:
        logger.warning(
            "Per-vowel formant analysis falling back to unweighted medians: no segment "
            "had a positive weight."
        )
        f1s = [s.f1 for s in segments]
        f2s = [s.f2 for s in segments]
        f3s = [s.f3 for s in segments if s.f3 is not None]
        return (
            round(float(np.median(f1s)), 1),
            round(float(np.median(f2s)), 1),
            round(float(np.median(f3s)), 1) if f3s else None,
        )

    total_weight = sum(w for _, w in weighted)
    f1_weighted = round(float(sum(s.f1 * w for s, w in weighted) / total_weight), 1)
    f2_weighted = round(float(sum(s.f2 * w for s, w in weighted) / total_weight), 1)

    f3_pairs = [(s.f3, w) for s, w in weighted if s.f3 is not None]
    f3_weighted = (
        round(float(sum(f3 * w for f3, w in f3_pairs) / sum(w for _, w in f3_pairs)), 1)
        if f3_pairs
        else None
    )

    return f1_weighted, f2_weighted, f3_weighted
