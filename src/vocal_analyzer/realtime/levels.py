"""Fast realtime level, clipping, and silence helpers."""

from __future__ import annotations

from dataclasses import dataclass
from math import log10

import numpy as np

DBFS_FLOOR_DB = -120.0
DEFAULT_SILENCE_RMS = 1e-4
DEFAULT_CLIPPING_THRESHOLD = 0.999


@dataclass(frozen=True)
class LevelMetrics:
    """Immediate input level metrics for one frame or packet."""

    sample_count: int
    rms: float
    peak: float
    rms_dbfs: float | None
    peak_dbfs: float | None
    clipping_fraction: float
    is_silence: bool


def amplitude_to_dbfs(value: float, *, floor_db: float = DBFS_FLOOR_DB) -> float | None:
    """Convert a 0..1 full-scale amplitude to dBFS, or None for silence."""
    if value <= 0:
        return None
    db = 20.0 * log10(value)
    return max(floor_db, db)


def compute_level_metrics(
    samples: np.ndarray,
    *,
    silence_rms: float = DEFAULT_SILENCE_RMS,
    clipping_threshold: float = DEFAULT_CLIPPING_THRESHOLD,
) -> LevelMetrics:
    """Return realtime-safe level and clipping metrics for mono float samples."""
    if silence_rms < 0:
        raise ValueError("silence_rms must be non-negative")
    if not 0 < clipping_threshold <= 1.0:
        raise ValueError("clipping_threshold must be in (0, 1]")
    mono = np.asarray(samples, dtype=np.float32)
    if mono.ndim != 1:
        raise ValueError("samples must be a mono 1-D array")
    if not np.all(np.isfinite(mono)):
        raise ValueError("samples must be finite")
    if len(mono) == 0:
        return LevelMetrics(
            sample_count=0,
            rms=0.0,
            peak=0.0,
            rms_dbfs=None,
            peak_dbfs=None,
            clipping_fraction=0.0,
            is_silence=True,
        )

    abs_samples = np.abs(mono)
    rms = float(np.sqrt(np.mean(np.square(mono, dtype=np.float64))))
    peak = float(np.max(abs_samples))
    clipping_fraction = float(np.mean(abs_samples >= clipping_threshold))
    is_silence = rms <= silence_rms
    return LevelMetrics(
        sample_count=len(mono),
        rms=rms,
        peak=peak,
        rms_dbfs=None if is_silence else amplitude_to_dbfs(rms),
        peak_dbfs=None if peak <= 0 else amplitude_to_dbfs(peak),
        clipping_fraction=clipping_fraction,
        is_silence=is_silence,
    )

