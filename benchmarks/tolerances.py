"""Metric tolerances for baseline regression comparison."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class MetricTolerance:
    """Absolute and relative tolerance for one metric."""

    absolute: float
    relative: float | None = None

    def __post_init__(self) -> None:
        if not isfinite(self.absolute):
            raise ValueError("MetricTolerance.absolute must be finite")
        if self.absolute < 0:
            raise ValueError("MetricTolerance.absolute must be non-negative")
        if self.relative is not None:
            if not isfinite(self.relative):
                raise ValueError("MetricTolerance.relative must be finite")
            if self.relative < 0:
                raise ValueError("MetricTolerance.relative must be non-negative")

    def allowed_delta(self, expected: float) -> float:
        relative_delta = abs(expected) * self.relative if self.relative is not None else 0.0
        return max(self.absolute, relative_delta)


METRIC_TOLERANCES: dict[str, MetricTolerance] = {
    "pitch.mean": MetricTolerance(absolute=5.0, relative=0.01),
    "pitch.median": MetricTolerance(absolute=5.0, relative=0.01),
    "pitch.min": MetricTolerance(absolute=8.0, relative=0.03),
    "pitch.max": MetricTolerance(absolute=8.0, relative=0.03),
    "pitch.std_dev": MetricTolerance(absolute=5.0, relative=0.05),
    "pitch.std_dev_semitones": MetricTolerance(absolute=0.5, relative=0.1),
    "pitch.range": MetricTolerance(absolute=8.0, relative=0.05),
    "pitch.percentage_voiced": MetricTolerance(absolute=0.05, relative=0.03),
    "formants.f1_median": MetricTolerance(absolute=80.0, relative=0.03),
    "formants.f2_median": MetricTolerance(absolute=120.0, relative=0.03),
    "formants.f3_median": MetricTolerance(absolute=150.0, relative=0.03),
    "formants.f4_median": MetricTolerance(absolute=180.0, relative=0.04),
    "formants.formant_ceiling_hz": MetricTolerance(absolute=50.0),
    "formants.formant_dispersion_hz": MetricTolerance(absolute=40.0, relative=0.03),
    "formants.vtl_cm": MetricTolerance(absolute=0.4, relative=0.03),
    "formants.per_vowel.aggregate.f1_median": MetricTolerance(absolute=80.0, relative=0.03),
    "formants.per_vowel.aggregate.f2_median": MetricTolerance(absolute=120.0, relative=0.03),
    "formants.per_vowel.aggregate.f3_median": MetricTolerance(absolute=150.0, relative=0.03),
    "harmonicity.mean_hnr_db": MetricTolerance(absolute=2.0, relative=0.05),
    "intensity.mean_db": MetricTolerance(absolute=3.0, relative=0.05),
    "voice_quality.raw_h1_h2_db": MetricTolerance(absolute=1.0, relative=0.1),
    "voice_quality.corrected_h1_h2_db": MetricTolerance(absolute=1.0, relative=0.1),
    "voice_quality.h1_a3_db": MetricTolerance(absolute=1.0, relative=0.1),
    "voice_quality.residual_h1_db": MetricTolerance(absolute=1.0, relative=0.1),
    "voice_quality.cpps_db": MetricTolerance(absolute=2.0, relative=0.1),
    "voice_quality.jitter_local_percent": MetricTolerance(absolute=0.05, relative=0.25),
    "voice_quality.shimmer_local_percent": MetricTolerance(absolute=0.5, relative=0.25),
    "sibilants.center_of_gravity_hz": MetricTolerance(absolute=500.0, relative=0.08),
    "sibilants.spread_hz": MetricTolerance(absolute=300.0, relative=0.15),
    "sibilants.skewness": MetricTolerance(absolute=0.5),
    "sibilants.kurtosis": MetricTolerance(absolute=1.0),
}
