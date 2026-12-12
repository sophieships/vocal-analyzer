"""Fundamental frequency (F0) extraction and statistics."""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass

import numpy as np
import parselmouth

from vocal_analyzer.engine.saved import core, measure, optional, pcm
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
    samples, rate = pcm(sound)
    # At the lowest supported floor, allow two periods plus interpolation neighbors.
    window = max(0.050, (math.ceil(2 * rate / floor) + 4) / rate)
    if sys.platform == "emscripten":
        return core.pitch_track(samples, rate, floor, ceiling, hop, window)

    frames = core.track_pitch_viterbi(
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
    data = measure("pitch_summary", track.frequencies_hz, track.times_s)
    result = PitchResult(
        mean=float(data[0]),
        median=float(data[1]),
        min=float(data[2]),
        max=float(data[3]),
        std_dev=float(data[4]),
        range=float(data[5]),
        percentage_voiced=float(data[6]),
        std_dev_semitones=optional(data[7]),
        effective_floor_hz=track.effective_floor_hz,
        effective_ceiling_hz=track.effective_ceiling_hz,
        p5_hz=optional(data[8]),
        p25_hz=optional(data[9]),
        p75_hz=optional(data[10]),
        p95_hz=optional(data[11]),
        iqr_hz=optional(data[12]),
        pitch_dynamism_quotient=optional(data[13]),
    )
    mask = np.zeros(len(track.frequencies_hz), dtype=bool)
    mask[data[14::3].astype(int)] = True
    return result, VoicedFrameInfo(data[15::3].copy(), mask, len(mask))
