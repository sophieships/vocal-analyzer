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
    "pitch.range": MetricTolerance(absolute=8.0, relative=0.05),
    "pitch.percentage_voiced": MetricTolerance(absolute=0.05, relative=0.03),
    "formants.f1_median": MetricTolerance(absolute=80.0, relative=0.03),
    "formants.f2_median": MetricTolerance(absolute=120.0, relative=0.03),
    "formants.f3_median": MetricTolerance(absolute=150.0, relative=0.03),
    "formants.per_vowel.aggregate.f1_median": MetricTolerance(absolute=80.0, relative=0.03),
    "formants.per_vowel.aggregate.f2_median": MetricTolerance(absolute=120.0, relative=0.03),
    "formants.per_vowel.aggregate.f3_median": MetricTolerance(absolute=150.0, relative=0.03),
    "harmonicity.mean_hnr_db": MetricTolerance(absolute=2.0, relative=0.05),
}
