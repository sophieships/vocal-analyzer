"""Pairwise capture checks for stored recordings."""

from __future__ import annotations

from dataclasses import dataclass

from vocal_analyzer.engine.constants import LOW_SAMPLE_RATE_SKIP_HZ
from vocal_analyzer.models.results import AudioInfo


@dataclass(frozen=True)
class CaptureComparison:
    """Only conditions known for both recordings contribute mismatch reasons."""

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
    for left, right, threshold, reason in (
        (a.effective_bandwidth_hz, b.effective_bandwidth_hz, 2000, "effective_bandwidth_mismatch"),
        (a.noise_floor_dbfs, b.noise_floor_dbfs, 15, "noise_floor_mismatch"),
        (a.estimated_snr_db, b.estimated_snr_db, 15, "snr_mismatch"),
    ):
        if left is not None and right is not None and abs(left - right) >= threshold:
            reasons.append(reason)
    return CaptureComparison(tuple(reasons))
