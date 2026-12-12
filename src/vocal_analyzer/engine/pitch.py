"""Fundamental frequency (F0) extraction and statistics."""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass

import numpy as np
import parselmouth

from vocal_analyzer.models.results import PitchResult


@dataclass
class VoicedFrameInfo:
    """Information about voiced frames, shared with other analysis modules."""

    voiced_times: np.ndarray  # timestamps of voiced frames
    voiced_mask: np.ndarray  # boolean mask over all frames
    total_frames: int


@dataclass(frozen=True)
class PitchFrameTrack:
    """Frame-level pitch extraction payload."""

    frequencies_hz: np.ndarray
    times_s: np.ndarray
    effective_floor_hz: float
    effective_ceiling_hz: float


_DEFAULT_FLOOR = 75.0
_DEFAULT_CEILING = 600.0


def _track(sound: parselmouth.Sound, floor: float, ceiling: float, hop: float) -> np.ndarray:
    """Return frame centers and F0 in Hz, with zero for unvoiced frames."""
    rate = round(sound.sampling_frequency)
    samples = sound.values[0] if sound.n_channels == 1 else sound.values.mean(axis=0)
    # At the lowest supported floor, allow two periods plus interpolation neighbors.
    window = max(0.050, (math.ceil(2 * rate / floor) + 4) / rate)
    if sys.platform == "emscripten":
        from pyodide.ffi import to_js

        from __main__ import _pitch_track

        pairs = _pitch_track(to_js(samples), rate, floor, ceiling, hop, window)
        return np.asarray(pairs.to_py(), dtype=float).reshape(-1, 2)

    from vocal_analyzer_core import track_pitch_viterbi

    frames = track_pitch_viterbi(
        samples, rate, pitch_floor_hz=floor, pitch_ceiling_hz=ceiling, hop_s=hop, window_s=window
    )
    return np.array([(f["time_s"], f["f0_hz"] or 0.0) for f in frames]).reshape(-1, 2)


def adaptive_pitch_bounds(frequencies: np.ndarray) -> tuple[float, float]:
    """Narrow a 60-700 Hz first pass to the speaker (De Looze & Hirst, 2008)."""
    voiced = frequencies[frequencies > 0]
    if voiced.size < 4:
        return _DEFAULT_FLOOR, _DEFAULT_CEILING
    q1, q3 = np.percentile(voiced, [25, 75])
    return round(max(60.0, 0.75 * float(q1)), 1), round(min(700.0, 1.5 * float(q3)), 1)


def extract_pitch_frame_track(
    sound: parselmouth.Sound,
    pitch_floor: float = _DEFAULT_FLOOR,
    pitch_ceiling: float = _DEFAULT_CEILING,
    adaptive: bool = True,
    *,
    time_step: float | None = None,
) -> PitchFrameTrack:
    """Extract frame-level F0 values with the same bounds policy as summaries."""
    if adaptive and pitch_floor == _DEFAULT_FLOOR and pitch_ceiling == _DEFAULT_CEILING:
        wide = _track(sound, 60.0, 700.0, 0.010)
        pitch_floor, pitch_ceiling = adaptive_pitch_bounds(wide[:, 1])

    frames = _track(sound, pitch_floor, pitch_ceiling, 0.010 if time_step is None else time_step)
    return PitchFrameTrack(
        frequencies_hz=frames[:, 1],
        times_s=frames[:, 0] + sound.xmin,
        effective_floor_hz=pitch_floor,
        effective_ceiling_hz=pitch_ceiling,
    )


def extract_pitch(
    sound: parselmouth.Sound,
    pitch_floor: float = _DEFAULT_FLOOR,
    pitch_ceiling: float = _DEFAULT_CEILING,
    adaptive: bool = True,
) -> tuple[PitchResult, VoicedFrameInfo]:
    """Extract F0 statistics from a sound.

    Returns the pitch result and voiced frame info (used by formant extraction
    to sample only at voiced time points).

    When *adaptive* is True and floor/ceiling are at their defaults, a two-pass
    approach (De Looze & Hirst 2008) narrows the search range to the speaker's
    actual pitch range before the definitive extraction.
    """
    track = extract_pitch_frame_track(
        sound,
        pitch_floor=pitch_floor,
        pitch_ceiling=pitch_ceiling,
        adaptive=adaptive,
    )
    return summarize_pitch_frame_track(track)


def summarize_pitch_frame_track(
    track: PitchFrameTrack,
) -> tuple[PitchResult, VoicedFrameInfo]:
    """Summarize F0 and voicing with pitch range from P5 to P95 of the voiced frames.

    Compute percentiles with NumPy's linear interpolation and round the span
    after subtracting the two endpoints.
    """
    pitch_values = track.frequencies_hz
    voiced_mask = pitch_values > 0
    voiced_values = pitch_values[voiced_mask]

    if len(voiced_values) == 0:
        return (
            PitchResult(
                mean=0.0,
                median=0.0,
                min=0.0,
                max=0.0,
                std_dev=0.0,
                range=0.0,
                percentage_voiced=0.0,
                std_dev_semitones=None,
                effective_floor_hz=track.effective_floor_hz,
                effective_ceiling_hz=track.effective_ceiling_hz,
            ),
            VoicedFrameInfo(
                voiced_times=np.array([]),
                voiced_mask=voiced_mask,
                total_frames=len(pitch_values),
            ),
        )

    # Collect timestamps of voiced frames for formant sampling
    voiced_times = track.times_s[voiced_mask]

    percentage_voiced = len(voiced_values) / len(pitch_values)
    std_dev_semitones = _std_dev_semitones(voiced_values)
    # Distribution-first F0 summary (2026 audit §1). Percentiles are
    # more robust than absolute min/max for tracking — p5 is the
    # "habitual lower limit" (Leyns et al. 2024), p95 the habitual
    # upper, and IQR summarizes the speaker's typical range without
    # being dominated by the occasional creak or falsetto frame.
    p5, p25, p75, p95 = (
        float(v) for v in np.percentile(voiced_values, [5, 25, 75, 95], method="linear")
    )
    iqr_hz = p75 - p25
    pitch_mean = float(np.mean(voiced_values))
    pitch_std = float(np.std(voiced_values))
    # Pitch Dynamism Quotient (PDQ = SD / mean). Treated as descriptive
    # only; null when mean is not a positive value.
    pitch_dynamism_quotient = pitch_std / pitch_mean if pitch_mean > 0 else None

    result = PitchResult(
        mean=round(pitch_mean, 1),
        median=round(float(np.median(voiced_values)), 1),
        min=round(float(np.min(voiced_values)), 1),
        max=round(float(np.max(voiced_values)), 1),
        std_dev=round(pitch_std, 1),
        range=round(p95 - p5, 1),
        percentage_voiced=round(percentage_voiced, 3),
        std_dev_semitones=round(std_dev_semitones, 2),
        effective_floor_hz=track.effective_floor_hz,
        effective_ceiling_hz=track.effective_ceiling_hz,
        p5_hz=round(p5, 1),
        p25_hz=round(p25, 1),
        p75_hz=round(p75, 1),
        p95_hz=round(p95, 1),
        iqr_hz=round(iqr_hz, 1),
        pitch_dynamism_quotient=(
            round(pitch_dynamism_quotient, 3) if pitch_dynamism_quotient is not None else None
        ),
    )

    voiced_info = VoicedFrameInfo(
        voiced_times=voiced_times,
        voiced_mask=voiced_mask,
        total_frames=len(pitch_values),
    )

    return result, voiced_info


def _std_dev_semitones(voiced_values: np.ndarray) -> float:
    """Return pitch variability on a semitone scale around the median F0."""
    if len(voiced_values) == 0:
        return 0.0

    median_f0 = float(np.median(voiced_values))
    if median_f0 <= 0:
        return 0.0

    semitone_values = 12 * np.log2(voiced_values / median_f0)
    return float(np.std(semitone_values))
