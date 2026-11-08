"""Reference pitch tracks and their sampling onto the analyzer frame grid."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Track:
    """Frame-centre times and F0 values; 0 marks an unvoiced frame."""

    times_s: np.ndarray
    hz: np.ndarray


def nearest_frame_values(source: Track, target_times_s: np.ndarray) -> np.ndarray:
    """Sample a track at target times by nearest frame centre.

    A target further than half a source hop from every source frame reads unvoiced (0).
    """
    if source.times_s.size < 2:
        raise ValueError("nearest_frame_values needs a source track of at least two frames")
    hop = float(np.median(np.diff(source.times_s)))
    index = np.clip(np.searchsorted(source.times_s, target_times_s), 1, source.times_s.size - 1)
    left = index - 1
    take_left = np.abs(target_times_s - source.times_s[left]) <= np.abs(
        source.times_s[index] - target_times_s
    )
    nearest = np.where(take_left, left, index)
    values = np.nan_to_num(source.hz[nearest], nan=0.0)
    distance = np.abs(source.times_s[nearest] - target_times_s)
    return np.where(distance <= hop / 2 + 1e-9, values, 0.0)
