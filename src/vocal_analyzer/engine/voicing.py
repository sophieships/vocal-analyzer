"""Helpers for applying voiced-frame gating to time-sampled analyses."""

from __future__ import annotations

import numpy as np

# 0.02s is ~2 pitch frames at the default 10ms step; wide enough to bridge
# single-frame voicing dropouts without leaking into genuine silence.
DEFAULT_VOICING_TOLERANCE_S = 0.02

# Frames that lie exactly ``tolerance_s`` from a voiced frame are voiced. The
# frame times come from Praat grids (``x1 + i * dx``), and whether that sum is
# fused (FMA on native arm64) or rounded twice (x86_64, WASM) changes its last
# bit, so an exact tie compares as 0.019999999999999574 on one platform and
# 0.020000000000000018 on another (#595). Widening the comparison by 1 ns moves
# the decision point off every such tie: the rounding error of a timestamp
# below one hour is under 1e-12 s, 1000 times smaller, and one audio sample at
# 192 kHz (5.2 us) is 5000 times larger, so no frame that is a sample or more
# beyond the tolerance is admitted.
_BOUNDARY_SLACK_S = 1e-9


def validate_voiced_times(voiced_times: np.ndarray) -> None:
    """Reject voiced_times shapes that would silently corrupt gating.

    Validation lives at the engine boundary (callers of formant
    extraction), not inside the per-frame ``is_near_voiced_time`` call,
    so the cost is paid once per analysis instead of once per sample.

    Raises:
        TypeError: if ``voiced_times`` is ``None``. Passing ``None``
            would silently disable voicing gating; see issue #83 for
            the rehydration landmine context.
        ValueError: if ``voiced_times`` is not a 1-D array, contains
            NaN/inf, or is not sorted ascending. ``np.searchsorted``
            produces wrong indices on unsorted input, nonsense on
            multi-D arrays, and undefined ordering on NaN (NaN
            compares as not-less-not-greater to any value), so we
            reject all three at the boundary instead of letting them
            corrupt downstream gating decisions.
    """
    if voiced_times is None:
        raise TypeError(
            "voiced_times is required and must be a sorted 1-D ndarray. "
            "Passing None would silently disable voicing gating and "
            "reintroduce ungated formant extraction. If you reached this from a "
            "rehydrated AnalysisResult, the voiced_times sidecar was "
            "intentionally dropped during serialization (see "
            "models/results.py) — recompute it from the audio."
        )
    if voiced_times.ndim != 1:
        raise ValueError(f"voiced_times must be 1-D; got ndim={voiced_times.ndim}")
    # Finiteness must be checked before the sort check: np.diff on NaN
    # yields NaN, and `NaN >= 0` is False, so an unfinite array would
    # trip the sort guard with a confusing "unsorted" error instead of
    # the real "not finite" cause.
    if len(voiced_times) > 0 and not np.all(np.isfinite(voiced_times)):
        raise ValueError(
            "voiced_times must contain only finite values; got NaN or inf. "
            "np.searchsorted has undefined behaviour on NaN because NaN "
            "compares as not-less-not-greater to any value."
        )
    if len(voiced_times) > 1 and not np.all(np.diff(voiced_times) >= 0):
        raise ValueError(
            "voiced_times must be sorted ascending; np.searchsorted will "
            "produce wrong indices on unsorted input."
        )


def is_near_voiced_time(
    time_s: float,
    voiced_times: np.ndarray,
    tolerance_s: float = DEFAULT_VOICING_TOLERANCE_S,
) -> bool:
    """Return whether ``time_s`` lies within ``tolerance_s`` of voiced audio.

    The comparison is inclusive: a frame exactly ``tolerance_s`` away counts
    as voiced even when floating-point rounding puts the computed distance a
    few ulps above the tolerance (see ``_BOUNDARY_SLACK_S``).

    ``voiced_times`` must be a (possibly empty) sorted 1-D array. An empty
    array means "no voiced frames in this recording" and always returns
    ``False``. Passing ``None`` is a programmer error: callers that want
    to opt out of gating should skip the call entirely, not forward a
    ``None`` sentinel.
    """
    if voiced_times is None:
        raise TypeError(
            "voiced_times must be an ndarray; pass np.array([]) to indicate 'no voiced frames'."
        )
    if len(voiced_times) == 0:
        return False

    limit_s = tolerance_s + _BOUNDARY_SLACK_S
    insertion_index = int(np.searchsorted(voiced_times, time_s))
    if (
        insertion_index < len(voiced_times)
        and abs(float(voiced_times[insertion_index]) - time_s) <= limit_s
    ):
        return True
    return (
        insertion_index > 0
        and abs(time_s - float(voiced_times[insertion_index - 1])) <= limit_s
    )
