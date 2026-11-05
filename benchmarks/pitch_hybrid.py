"""Hybrid pitch: shipped Praat voicing and pitch, with SwiftF0 choosing each frame's octave (#1279).

The hybrid keeps the baseline's voicing exactly: a baseline-unvoiced frame stays unvoiced and a
baseline-voiced frame stays voiced. On a voiced frame the value is ``baseline * 2**k`` with k in
{-1, 0, +1}, the k whose value is closest in cents to SwiftF0's ungated pitch on that frame.

The default rule has no tolerance and ignores SwiftF0's confidence. ``HybridRule`` can add a
tolerance (k moves only when the moved value lands within that many cents of SwiftF0) and a
confidence floor (k moves only on frames where SwiftF0's confidence reaches it); the harness
exposes both so every rule tried is a recorded, rerunnable run.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

OCTAVE_STEPS = np.array([-1, 0, 1])


@dataclass(frozen=True)
class HybridRule:
    """When SwiftF0 may move a baseline frame by an octave."""

    tolerance_cents: float | None = None
    min_confidence: float | None = None

    def describe(self) -> str:
        parts = ["k in {-1, 0, +1} nearest in cents to SwiftF0 ungated pitch"]
        if self.tolerance_cents is not None:
            parts.append(f"k != 0 only within {self.tolerance_cents:g} cents of SwiftF0")
        if self.min_confidence is not None:
            parts.append(f"k != 0 only at SwiftF0 confidence >= {self.min_confidence:g}")
        return "; ".join(parts)


NEAREST_OCTAVE = HybridRule()


def hybrid_octave_hz(
    baseline_hz: np.ndarray,
    swift_ungated_hz: np.ndarray,
    swift_confidence: np.ndarray,
    rule: HybridRule = NEAREST_OCTAVE,
) -> np.ndarray:
    """Return the hybrid F0 for frames on one grid; 0 marks an unvoiced frame.

    A frame with no SwiftF0 pitch (0) keeps the baseline value.
    """
    baseline = np.nan_to_num(np.asarray(baseline_hz, dtype=float), nan=0.0)
    swift = np.nan_to_num(np.asarray(swift_ungated_hz, dtype=float), nan=0.0)
    confidence = np.nan_to_num(np.asarray(swift_confidence, dtype=float), nan=0.0)
    hybrid = baseline.copy()
    frames = (baseline > 0) & (swift > 0)
    moved = baseline[frames, None] * 2.0 ** OCTAVE_STEPS[None, :]
    cents = np.abs(1200.0 * np.log2(moved / swift[frames, None]))
    best = np.argmin(cents, axis=1)
    k = OCTAVE_STEPS[best]
    allowed = np.ones(k.shape, dtype=bool)
    if rule.tolerance_cents is not None:
        allowed &= cents[np.arange(best.size), best] <= rule.tolerance_cents
    if rule.min_confidence is not None:
        allowed &= confidence[frames] >= rule.min_confidence
    hybrid[frames] = baseline[frames] * 2.0 ** np.where(allowed, k, 0)
    return hybrid
