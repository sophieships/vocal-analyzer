"""Verify the concurrent microphone channel and derive the instrumental labels."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy import fft, signal

from benchmarks.validation import arctic_egg_derive, egg_f0

FEATURE_RATE_HZ = 4000
ALIGN_HOP_S = 0.02
ANCHOR_FRAMES = 200
ANCHOR_POSITIONS = (0.10, 0.25, 0.40, 0.55, 0.70, 0.85)
MIN_CORRELATION = 0.45
MAX_OFFSET_SPREAD_S = 0.20
MIN_CHANNEL_MARGIN = 0.10
REFERENCE_STEP_S = 0.01


@dataclass(frozen=True)
class Alignment:
    microphone: int
    offset_s: float
    correlation: float
    margin: float
    anchors: int
    spread_s: float
    windows_s: tuple[tuple[float, float], ...] = ()


def read_pcm16(path: Path) -> tuple[np.ndarray, int]:
    """Return channels separately at their native sample rate."""
    with path.open("rb") as payload:
        samples, rate = arctic_egg_derive.read_wav(payload, normalize=False)
    if samples.shape[0] not in (1, 2):
        raise ValueError(f"Expected mono or stereo PCM16 in {path.name}")
    return samples, rate


def speech_features(samples: np.ndarray, rate: int) -> np.ndarray:
    """Log band energies on a common clock, emphasizing acoustic speech above 600 Hz."""
    divisor = math.gcd(rate, FEATURE_RATE_HZ)
    resampled = signal.resample_poly(
        samples.astype(np.float32), FEATURE_RATE_HZ // divisor, rate // divisor
    )
    hop = round(FEATURE_RATE_HZ * ALIGN_HOP_S)
    blocks = resampled[: resampled.size // hop * hop].reshape(-1, hop)
    power = np.abs(fft.rfft(blocks * signal.windows.hann(hop).astype(np.float32))) ** 2
    return np.stack(
        [np.log1p(power[:, low:high].sum(axis=1)) for low, high in ((12, 20), (20, 30), (30, 40))],
        axis=1,
    )


def _anchor_starts(task_frames: int) -> tuple[int, ...]:
    return tuple(round((task_frames - ANCHOR_FRAMES) * fraction) for fraction in ANCHOR_POSITIONS)


def _anchor_matches(recording: np.ndarray, task: np.ndarray) -> list[tuple[int, float]]:
    """Match six windows anywhere on the EGG recorder's clock."""
    running_sum = np.vstack([np.zeros(recording.shape[1]), np.cumsum(recording, axis=0)])
    running_ss = np.r_[0.0, np.cumsum(np.sum(recording**2, axis=1))]
    sums = running_sum[ANCHOR_FRAMES:] - running_sum[:-ANCHOR_FRAMES]
    ss = running_ss[ANCHOR_FRAMES:] - running_ss[:-ANCHOR_FRAMES]
    variance = np.maximum(ss - np.sum(sums**2, axis=1) / ANCHOR_FRAMES, 0.0)
    matches = []
    for start in _anchor_starts(len(task)):
        anchor = task[start : start + ANCHOR_FRAMES].astype(float)
        anchor -= anchor.mean(axis=0)
        numerator = sum(
            signal.correlate(column, sample, mode="valid")
            for column, sample in zip(recording.T, anchor.T, strict=True)
        )
        correlation = numerator / np.maximum(1e-9, np.linalg.norm(anchor) * np.sqrt(variance))
        best = int(correlation.argmax())
        matches.append((best - start, float(correlation[best])))
    return matches


def find_alignment(channels: tuple[np.ndarray, np.ndarray], task: np.ndarray) -> Alignment:
    """Require repeated, consistent matches and a clear winning microphone channel."""
    if min(len(task), *(len(channel) for channel in channels)) < ANCHOR_FRAMES:
        raise ValueError("Audio is too short to verify Reed channel alignment")
    task_starts = _anchor_starts(len(task))
    candidates = []
    for index, channel in enumerate(channels):
        matches = [
            (offset, score, task_starts[anchor] + offset)
            for anchor, (offset, score) in enumerate(_anchor_matches(channel.astype(float), task))
            if score >= MIN_CORRELATION
        ]
        clusters = (
            [
                match
                for match in matches
                if 0 <= (match[0] - start) * ALIGN_HOP_S <= MAX_OFFSET_SPREAD_S
            ]
            for start, _, _ in matches
        )
        cluster = max(
            (group for group in clusters if len(group) >= 3),
            key=lambda group: sum(score for _, score, _ in group),
            default=None,
        )
        if cluster:
            offsets, scores, starts = zip(*cluster, strict=True)
            candidates.append((sum(scores) / len(ANCHOR_POSITIONS), index, offsets, scores, starts))
    candidates.sort(reverse=True)
    if not candidates:
        raise ValueError("No consistent alignment for the Reed task")
    strength, mic, offsets, scores, starts = candidates[0]
    margin = strength - (candidates[1][0] if len(candidates) == 2 else 0.0)
    if margin < MIN_CHANNEL_MARGIN:
        raise ValueError("Ambiguous microphone channel in the Reed EGG WAV")
    return Alignment(
        mic,
        float(np.median(offsets)) * ALIGN_HOP_S,
        float(np.median(scores)),
        margin,
        len(offsets),
        (max(offsets) - min(offsets)) * ALIGN_HOP_S,
        tuple((start * ALIGN_HOP_S, (start + ANCHOR_FRAMES) * ALIGN_HOP_S) for start in starts),
    )


def creak_frames(
    closures_s: np.ndarray, times_s: np.ndarray, *, clipped: np.ndarray | None = None
) -> np.ndarray:
    """Flag runs of at least 40 ms of locally irregular EGG closure intervals.

    Require four cycles of 2-40 ms in an 80 ms window, with at least two
    consecutive-period ratios of 1.3 or greater within that window.
    """
    periods = np.diff(closures_s)
    valid = (periods >= 0.002) & (periods <= 0.040)
    longer = np.maximum(periods[1:], periods[:-1])
    shorter = np.minimum(periods[1:], periods[:-1])
    changes = valid[:-1] & valid[1:] & (longer >= 1.3 * shorter)
    left = np.searchsorted(closures_s, times_s - 0.04)
    right = np.searchsorted(closures_s, times_s + 0.04)
    cycle_counts = np.r_[0, valid.cumsum()]
    change_counts = np.r_[0, changes.cumsum()]
    cycle_start = np.minimum(left, len(valid))
    change_start = np.minimum(left, len(changes))
    enough = cycle_counts[np.maximum(cycle_start, right - 1)] - cycle_counts[cycle_start]
    irregular = change_counts[np.maximum(change_start, right - 2)] - change_counts[change_start]
    flags = (enough >= 4) & (irregular >= 2)
    if clipped is not None:
        flags &= ~clipped
    edges = np.flatnonzero(np.diff(np.r_[False, flags, False]))
    for start, stop in edges.reshape(-1, 2):
        if stop - start < 4:
            flags[start:stop] = False
    return flags


def instrumental_reference(
    samples: np.ndarray, rate: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return masked EGG F0 and creak frames on a 10 ms grid."""
    times = np.arange(REFERENCE_STEP_S, len(samples) / rate, REFERENCE_STEP_S)
    reference = egg_f0.egg_reference(samples.astype(float) / 32768, rate, times)
    events = np.flatnonzero((samples == -32768) | (samples == 32767)) / rate
    left = np.searchsorted(events, times - 0.06)
    right = np.searchsorted(events, times + 0.06)
    clipped = right > left
    f0 = np.where(clipped, np.nan, reference.f0_hz)
    return times, f0, creak_frames(reference.closure_times_s, times, clipped=clipped)
