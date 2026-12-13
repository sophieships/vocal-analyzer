"""Pairwise capture checks for stored recordings."""

from __future__ import annotations

from dataclasses import dataclass

from vocal_analyzer.engine.constants import (
    CAPTURE_LEVEL_GAP_DB,
    LOW_SAMPLE_RATE_SKIP_HZ,
    NARROWBAND_MAX_HZ,
)
from vocal_analyzer.models.results import AudioInfo


@dataclass(frozen=True)
class CaptureComparison:
    """A known difference takes priority over missing setup information."""

    reasons: tuple[str, ...]

    @property
    def comparable(self) -> bool:
        return not self.reasons


def compare_capture_conditions(a: AudioInfo, b: AudioInfo) -> CaptureComparison:
    """Flag substantial channel or level differences, independent of metric values."""
    reasons = []
    if a.setup_fingerprint and b.setup_fingerprint and a.setup_fingerprint != b.setup_fingerprint:
        reasons.append("setup_fingerprint_mismatch")
    low, high = sorted((a.sample_rate, b.sample_rate))
    if low < LOW_SAMPLE_RATE_SKIP_HZ <= high or high >= 2 * low:
        reasons.append("sample_rate_mismatch")
    if a.effective_bandwidth_hz is not None and b.effective_bandwidth_hz is not None:
        lower, upper = sorted((a.effective_bandwidth_hz, b.effective_bandwidth_hz))
        if lower <= NARROWBAND_MAX_HZ < upper:
            reasons.append("effective_bandwidth_mismatch")
    for left, right, reason in (
        (a.noise_floor_dbfs, b.noise_floor_dbfs, "noise_floor_mismatch"),
        (a.estimated_snr_db, b.estimated_snr_db, "snr_mismatch"),
    ):
        if left is not None and right is not None and abs(left - right) >= CAPTURE_LEVEL_GAP_DB:
            reasons.append(reason)
    if not reasons and not (a.setup_fingerprint and b.setup_fingerprint):
        reasons.append("setup_unknown")
    return CaptureComparison(tuple(reasons))
