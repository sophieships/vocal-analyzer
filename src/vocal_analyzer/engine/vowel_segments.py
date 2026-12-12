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
from dataclasses import astuple

import numpy as np
import parselmouth

from vocal_analyzer.engine.intensity import intensity_track
from vocal_analyzer.engine.pitch import VoicedFrameInfo
from vocal_analyzer.engine.saved import BurgTrack, burg, measure, optional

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
logger = logging.getLogger(__name__)


def _voicing_gap(info: VoicedFrameInfo) -> float:
    times = info.voiced_times
    indices = np.flatnonzero(info.voiced_mask)
    # Divide by frame-index separation so true unvoiced frames do not inflate
    # the pitch step. Half a step covers each voiced frame's own cell only:
    # even one missing pitch frame retains a full unvoiced cell between them.
    step = float(np.median(np.diff(times) / np.diff(indices))) if len(times) > 1 else 0.0
    return step / 2.0 + 1e-12


def _voicing_lookup(info: VoicedFrameInfo) -> Callable[[float], bool]:
    times = info.voiced_times
    maximum_gap = _voicing_gap(info)

    def is_voiced(time: float) -> bool:
        index = int(np.searchsorted(times, time))
        return any(
            0 <= candidate < len(times) and abs(float(times[candidate]) - time) <= maximum_gap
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

    intervals = measure(
        "nuclei",
        intensity.values_db,
        voiced_info.voiced_times,
        intensity.first_time_s,
        intensity.step_s,
        sound.get_total_duration(),
        _voicing_gap(voiced_info),
    )
    segments = []
    for start, end in intervals.reshape(-1, 2).tolist():
        segment = _measure_segment(start, end, formant, plausibility_ceiling)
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

    is_voiced = _voicing_lookup(voiced_info)

    measured: list[VowelSegment] = []
    for segment in aligned_segments:
        start = max(segment.start, 0.0)
        end = min(segment.end, sound_duration)
        if end <= start or end - start < MIN_SEGMENT_DURATION:
            continue
        measured_segment = _measure_segment(
            start, end, formant, plausibility_ceiling, is_voiced, segment
        )
        if measured_segment is not None:
            measured.append(measured_segment)
    # Adjacent dictionary phones can share a broad vowel class but differ in stress.
    if any(v.stress is not None for v in aligned_segments):
        return measured
    return _merge_overlapping(measured)


def _measure_segment(
    start: float,
    end: float,
    formant: BurgTrack,
    ceiling_hz: float,
    is_voiced: Callable[[float], bool] | None = None,
    aligned_segment: AlignedVowelSegment | None = None,
) -> VowelSegment | None:
    rows = [
        [formant.get_value_at_time(i, t) for i in (1, 2, 3)]
        for t in np.arange(start, end, 0.005)
        if is_voiced is None or is_voiced(t)
    ]
    data = measure("stable", rows, (), ceiling_hz)
    if not len(data):
        return None
    f1_median, f2_median, f3, stability = data.tolist()
    f3_median = optional(f3)
    vowel_class = (
        aligned_segment.vowel_class
        if aligned_segment is not None and aligned_segment.vowel_class in VALID_VOWEL_CLASS_NAMES
        else _classify_vowel(f1_median, f2_median)
    )

    return VowelSegment(
        start_time=round(start, 4),
        end_time=round(end, 4),
        duration=round(end - start, 4),
        f1=f1_median,
        f2=f2_median,
        f3=f3_median,
        stability_score=stability,
        vowel_class=vowel_class,
    )


def _classify_vowel(f1: float, f2: float) -> VowelClassName:
    """Classify a vowel segment by its F1/F2 position in vowel space.

    Uses normalized Euclidean distance to the nearest vowel class center.
    """
    centers = [(v["f1_center"], v["f2_center"]) for v in VOWEL_CLASSES.values()]
    return tuple(VOWEL_CLASSES)[int(measure("classify", centers, (), f1, f2)[0])]


def _merge_overlapping(segments: list[VowelSegment]) -> list[VowelSegment]:
    """Merge overlapping or adjacent segments with the same vowel class."""
    if len(segments) <= 1:
        return segments

    ordered_segments = sorted(segments, key=lambda s: s.start_time)
    names = tuple(VOWEL_CLASSES)
    rows = [(*astuple(s)[:7], names.index(s.vowel_class)) for s in ordered_segments]
    return [
        VowelSegment(a, b, d, f1, f2, optional(f3), score, names[int(k)])
        for a, b, d, f1, f2, f3, score, k in measure("merge", rows).reshape(-1, 8).tolist()
    ]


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
        values = _aggregate(segs).tolist()
        summaries.append(
            VowelClassSummary(
                cls_name, len(segs), values[3], values[6], optional(values[9]), values[4], values[7]
            )
        )
    return summaries


def _aggregate(segments: list[VowelSegment]) -> np.ndarray:
    rows = [[s.f1, s.f2, s.f3, s.stability_score, s.duration] for s in segments]
    return measure("aggregate", rows)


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

    return weighted_summary(segments)[:3]


def weighted_summary(segments: list[VowelSegment]) -> tuple[float, float, float | None, float]:
    values = _aggregate(segments)
    if not values[0]:
        logger.warning(
            "Per-vowel formant analysis falling back to unweighted medians: no segment "
            "had a positive weight."
        )
    return float(values[2]), float(values[5]), optional(values[8]), float(values[1])
