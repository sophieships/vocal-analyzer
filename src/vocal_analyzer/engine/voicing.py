"""Helpers for applying voiced-frame gating to time-sampled analyses."""

from __future__ import annotations

import numpy as np

# 0.02s is ~2 pitch frames at the default 10ms step; wide enough to bridge
# single-frame voicing dropouts without leaking into genuine silence.
DEFAULT_VOICING_TOLERANCE_S = 0.02


def is_near_voiced_time(
    time_s: float,
    voiced_times: np.ndarray,
    tolerance_s: float = DEFAULT_VOICING_TOLERANCE_S,
) -> bool:
    """Return whether ``time_s`` lies within ``tolerance_s`` of voiced audio.

    ``voiced_times`` must be a (possibly empty) sorted 1-D array. An empty
    array means "no voiced frames in this recording" and always returns
    ``False``. Passing ``None`` is a programmer error: callers that want
    to opt out of gating should skip the call entirely, not forward a
    ``None`` sentinel.
    """
    if voiced_times is None:
        raise TypeError(
            "voiced_times must be an ndarray; pass np.array([]) to indicate "
            "'no voiced frames'."
        )
    if len(voiced_times) == 0:
        return False

    insertion_index = int(np.searchsorted(voiced_times, time_s))
    if (
        insertion_index < len(voiced_times)
        and abs(float(voiced_times[insertion_index]) - time_s) <= tolerance_s
    ):
        return True
    return (
        insertion_index > 0
        and abs(time_s - float(voiced_times[insertion_index - 1])) <= tolerance_s
    )
