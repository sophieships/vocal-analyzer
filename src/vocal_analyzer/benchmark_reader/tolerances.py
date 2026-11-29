"""Metric tolerances for baseline regression comparison."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from math import isfinite

from vocal_analyzer.benchmark_reader.baselines import as_suite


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
    "voice_quality.cpps_db": MetricTolerance(absolute=2.0, relative=0.1),
    "voice_quality.alpha_ratio_db": MetricTolerance(absolute=1.0, relative=0.1),
    "voice_quality.hammarberg_index_db": MetricTolerance(absolute=1.0, relative=0.1),
    "voice_quality.spectral_slope_db_per_oct": MetricTolerance(absolute=2.0, relative=0.1),
    "voice_quality.jitter_local_percent": MetricTolerance(absolute=0.05, relative=0.25),
    "voice_quality.shimmer_local_percent": MetricTolerance(absolute=0.5, relative=0.25),
    "sibilants.center_of_gravity_hz": MetricTolerance(absolute=500.0, relative=0.08),
    "sibilants.spread_hz": MetricTolerance(absolute=300.0, relative=0.15),
    "sibilants.skewness": MetricTolerance(absolute=0.5),
    "sibilants.kurtosis": MetricTolerance(absolute=1.0),
}


# Baseline metrics skipped for one entry, keyed by entry_id. Other metrics of
# the entry, and this metric on every other entry, are still compared.
#
# pvqd-pt085-enss pitch.mean (issue 421 in the pre-release tracker):
# one borderline first-pass frame is voiced on macOS and unvoiced on Linux, so
# the adaptive pitch floor rounds to 72.1 vs 72.0 Hz. The floor sets the
# second pass's frame grid, and on this recording's two pitch clusters
# (~101 Hz and ~590 Hz) the 17 frames that switch cluster move the mean
# 13.2 Hz (258.1 vs 271.3). The median moves 0.6 Hz, and with production
# preprocessing both platforms give 261.6 Hz.
BASELINE_METRIC_EXEMPTIONS: dict[str, frozenset[str]] = {
    "pvqd-pt085-enss": frozenset({"pitch.mean"}),
}


GOLD_STANDARD_TOLERANCES = {
    "pitch.mean": MetricTolerance(absolute=30.0, relative=0.15),
    "pitch.median": MetricTolerance(absolute=15.0, relative=0.08),
    # KlattGrid targets are exact at synthesis time, but Burg formant
    # extraction shifts with high F0 and formant-ceiling stressors. Suite
    # overrides also apply to the SpAA rows that share this manifest.
    "formants.f1_median": MetricTolerance(absolute=120.0, relative=0.08),
    "formants.f2_median": MetricTolerance(absolute=180.0, relative=0.08),
    "formants.f3_median": MetricTolerance(absolute=220.0, relative=0.08),
}

# CAPE-V ratings run 0-100. 5 points is under the smallest per-target held-out
# MAE of the shipped model (roughness, 8.7), so a change that moves predictions
# by a meaningful part of the model's own error fails. Analyses with the formant
# ceiling search off get no prediction, so only the corridor-on leg compares them.
PERCEPTION_TOLERANCES = {
    f"voice_quality_perception.{target}": MetricTolerance(absolute=5.0)
    for target in ("severity", "roughness", "breathiness", "strain")
}

ANCHOR_METRIC_TOLERANCES = {
    "formants.f1_median": MetricTolerance(absolute=80.0),
    "formants.f2_median": MetricTolerance(absolute=120.0),
    "formants.f3_median": MetricTolerance(absolute=150.0),
}


def suite_metric_tolerances(suite_name: str) -> Mapping[str, MetricTolerance]:
    """Return suite overrides shared by saved comparisons and corpus manifests."""
    suite = as_suite(suite_name)
    if suite == "gold-standard":
        return GOLD_STANDARD_TOLERANCES
    if suite == "pvqd-pilot":
        return PERCEPTION_TOLERANCES
    if suite == "klattwerk-anchors":
        return ANCHOR_METRIC_TOLERANCES
    return {}


def comparison_tolerances(suite_name: str) -> Mapping[str, object]:
    """Resolve suite-specific criteria shared by comparisons and validation reports."""
    tolerances = METRIC_TOLERANCES | dict(suite_metric_tolerances(suite_name))
    if suite_name == "klattwerk-anchors":
        tolerances.pop("formants.f4_median")
    return tolerances


def allowed_delta(tolerance: object, expected: float) -> float:
    allowed_delta = getattr(tolerance, "allowed_delta", None)
    if not callable(allowed_delta):
        raise ValueError(f"Invalid metric tolerance for expected value {expected!r}")
    return float(allowed_delta(expected))
