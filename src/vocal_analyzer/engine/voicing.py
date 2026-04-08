"""Helpers for applying voiced-frame gating to time-sampled analyses."""

from __future__ import annotations

import numpy as np

DEFAULT_VOICING_TOLERANCE_S = 0.02


def _is_near_voiced_time(
    time_s: float,
    voiced_times: np.ndarray | None,
    tolerance_s: float = DEFAULT_VOICING_TOLERANCE_S,
) -> bool:
    """Return whether ``time_s`` lies within ``tolerance_s`` of voiced audio."""
    if voiced_times is None or len(voiced_times) == 0:
        return False

    insertion_index = int(np.searchsorted(voiced_times, time_s))
    if insertion_index < len(voiced_times):
        if abs(float(voiced_times[insertion_index]) - time_s) <= tolerance_s:
            return True
    if insertion_index > 0:
        if abs(time_s - float(voiced_times[insertion_index - 1])) <= tolerance_s:
            return True
    return False
