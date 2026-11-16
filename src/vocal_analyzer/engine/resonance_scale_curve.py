"""The shape of a resonance scale cost curve: its depth and its closest competing minimum.

A curve holds one summed cost per whole-bin shift (``resonance_scale.SHIFTS``). Its depth is
the maximum minus the cost at the arg-min. Its competitor is the lowest local minimum at
least ``COMPETITOR_MIN_BINS`` shifts from the arg-min, and its margin is the competitor's
cost above the arg-min's as a share of the depth: 0 when the competitor is as low as the
best, 1.0 when there is no competitor. The checks that chose these definitions are in
``benchmarks/RESONANCE_SCALE_CHECKS.md``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

COMPETITOR_MIN_BINS = 8


def local_minima(curve: Sequence[float] | np.ndarray) -> list[int]:
    """Indices lower than both neighbours; an end point needs only its one neighbour higher.
    A run of equal values counts once, at its first index."""
    values = np.asarray(curve, dtype=float)
    starts = np.flatnonzero(np.concatenate(([True], values[1:] != values[:-1])))
    runs = values[starts]
    lower_left = np.concatenate(([True], runs[1:] < runs[:-1]))
    lower_right = np.concatenate((runs[:-1] < runs[1:], [True]))
    return [int(i) for i in starts[lower_left & lower_right]]


@dataclass(frozen=True)
class CurveShape:
    """``competitor`` is the competing minimum's index in the curve, or None."""

    margin: float
    depth: float
    competitor: int | None


def curve_shape(curve: Sequence[float] | np.ndarray) -> CurveShape:
    """The depth, the competitor and the margin of a cost curve, at the curve's precision."""
    values = np.asarray(curve, dtype=float)
    best = int(np.argmin(values))
    depth = float(values.max() - values[best])
    rivals = [i for i in local_minima(values) if abs(i - best) >= COMPETITOR_MIN_BINS]
    if not rivals:
        return CurveShape(margin=1.0, depth=depth, competitor=None)
    rival = min(rivals, key=lambda i: values[i])
    return CurveShape(
        margin=float(values[rival] - values[best]) / depth, depth=depth, competitor=rival
    )
