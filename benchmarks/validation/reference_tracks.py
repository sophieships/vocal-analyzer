"""Reference pitch tracks sampled onto the analyzer frame grid and scored with PTDB metrics."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import parselmouth

from benchmarks.result_payloads import PitchReferencePayload
from benchmarks.validation import pitch_frame_metrics, ptdb_tug
from vocal_analyzer.engine.pitch import extract_pitch_frame_track


@dataclass(frozen=True)
class Track:
    """Frame-center times and F0 values; 0 marks an unvoiced frame."""

    times_s: np.ndarray
    hz: np.ndarray


# AC and CC agree when they read within this many cents of each other; an octave split is 1200.
DEFAULT_AGREEMENT_CENTS = 50.0
FRAME_TIME_TOLERANCE_S = 1e-9


def nearest_frame_values(source: Track, target_times_s: np.ndarray) -> np.ndarray:
    """Sample a track at target times by nearest frame center.

    Eligible centers lie within half a source hop, plus the time tolerance. Ties
    within that tolerance favor the earlier eligible frame. A target with no
    eligible center reads unvoiced (0).
    """
    if source.times_s.size < 2:
        raise ValueError("nearest_frame_values needs a source track of at least two frames")
    hop = float(np.median(np.diff(source.times_s)))
    index = np.clip(np.searchsorted(source.times_s, target_times_s), 1, source.times_s.size - 1)
    left = index - 1
    left_distance = np.abs(target_times_s - source.times_s[left])
    right_distance = np.abs(source.times_s[index] - target_times_s)
    limit = hop / 2 + FRAME_TIME_TOLERANCE_S
    left_eligible = left_distance <= limit
    right_eligible = right_distance <= limit
    take_left = left_eligible & (
        ~right_eligible | (left_distance <= right_distance + FRAME_TIME_TOLERANCE_S)
    )
    nearest = np.where(take_left, left, index)
    values = np.nan_to_num(source.hz[nearest], nan=0.0)
    return np.where(left_eligible | right_eligible, values, 0.0)


def agreement_labels(
    ac_hz: np.ndarray,
    cc_hz: np.ndarray,
    tolerance_cents: float = DEFAULT_AGREEMENT_CENTS,
) -> np.ndarray:
    """Combine AC and CC frames into labels: agreed F0, 0 for both unvoiced, NaN for ambiguous.

    The agreed value is the AC reading.
    """
    ac = np.nan_to_num(np.asarray(ac_hz, dtype=float), nan=0.0)
    cc = np.nan_to_num(np.asarray(cc_hz, dtype=float), nan=0.0)
    ac_voiced = ac > 0.0
    cc_voiced = cc > 0.0
    both = ac_voiced & cc_voiced
    cents = np.zeros_like(ac)
    cents[both] = np.abs(1200.0 * np.log2(ac[both] / cc[both]))
    labels = np.full(ac.shape, np.nan)
    labels[~ac_voiced & ~cc_voiced] = 0.0
    agreed = both & (cents <= tolerance_cents)
    labels[agreed] = ac[agreed]
    return labels


def evaluate_track_reference(
    audio_path: Path,
    method: str,
    reference_on_grid: Callable[[Path, np.ndarray], np.ndarray],
) -> PitchReferencePayload:
    """Score the shipped 10 ms pitch track against a reference sampled at its frame times."""
    sound = parselmouth.Sound(str(audio_path))
    track = extract_pitch_frame_track(sound, time_step=ptdb_tug.REFERENCE_TIME_STEP_S)
    return {
        "method": method,
        "time_step_s": ptdb_tug.REFERENCE_TIME_STEP_S,
        "gross_pitch_error_threshold": pitch_frame_metrics.GROSS_PITCH_ERROR_THRESHOLD,
        "alignment": "reference_nearest_frame_at_track_times",
        "effective_floor_hz": track.effective_floor_hz,
        "effective_ceiling_hz": track.effective_ceiling_hz,
        "metrics": pitch_frame_metrics.pitch_reference_metrics(
            list(reference_on_grid(audio_path, track.times_s)),
            np.nan_to_num(track.frequencies_hz, nan=0.0),
        ),
    }


def score_masked_reference(reference: np.ndarray, estimated: np.ndarray) -> dict[str, float | int]:
    """Score an estimate against a reference on the same grid; NaN reference frames are masked.

    Masked frames are left out of every metric and counted in ``masked_frames``.
    """
    if reference.shape != estimated.shape:
        raise ValueError("reference and estimated tracks must share one frame grid")
    scored = np.isfinite(reference)
    metrics = pitch_frame_metrics.pitch_reference_metrics(
        reference[scored].tolist(), estimated[scored]
    )
    metrics["masked_frames"] = int((~scored).sum())
    return metrics


def evaluate_masked_reference(
    audio_path: Path,
    *,
    method: str,
    alignment: str,
    time_step_s: float,
    times_s: np.ndarray,
    reference_hz: np.ndarray,
) -> PitchReferencePayload:
    """Score the shipped pitch track, read at the reference frame times, against the reference."""
    sound = parselmouth.Sound(str(audio_path))
    track = extract_pitch_frame_track(sound, time_step=time_step_s)
    estimated = nearest_frame_values(Track(track.times_s, track.frequencies_hz), times_s)
    return {
        "method": method,
        "time_step_s": time_step_s,
        "gross_pitch_error_threshold": pitch_frame_metrics.GROSS_PITCH_ERROR_THRESHOLD,
        "alignment": alignment,
        "effective_floor_hz": track.effective_floor_hz,
        "effective_ceiling_hz": track.effective_ceiling_hz,
        "metrics": score_masked_reference(reference_hz, estimated),
    }
