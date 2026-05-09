from __future__ import annotations

import pytest

from benchmarks.tolerances import METRIC_TOLERANCES, MetricTolerance


def test_allowed_delta_prefers_larger_of_absolute_and_relative() -> None:
    tolerance = MetricTolerance(absolute=5.0, relative=0.1)

    assert tolerance.allowed_delta(20.0) == 5.0
    assert tolerance.allowed_delta(100.0) == 10.0


def test_metric_tolerance_rejects_negative_absolute() -> None:
    with pytest.raises(ValueError, match="absolute must be non-negative"):
        MetricTolerance(absolute=-1.0)


def test_metric_tolerance_rejects_negative_relative() -> None:
    with pytest.raises(ValueError, match="relative must be non-negative"):
        MetricTolerance(absolute=1.0, relative=-0.1)


def test_metric_tolerance_rejects_nan_absolute() -> None:
    with pytest.raises(ValueError, match="absolute must be finite"):
        MetricTolerance(absolute=float("nan"))


def test_metric_tolerance_rejects_nan_relative() -> None:
    with pytest.raises(ValueError, match="relative must be finite"):
        MetricTolerance(absolute=1.0, relative=float("nan"))


def test_metric_tolerance_rejects_infinite_absolute() -> None:
    with pytest.raises(ValueError, match="absolute must be finite"):
        MetricTolerance(absolute=float("inf"))


def test_metric_tolerance_rejects_infinite_relative() -> None:
    with pytest.raises(ValueError, match="relative must be finite"):
        MetricTolerance(absolute=1.0, relative=float("inf"))


def test_metric_tolerances_include_new_science_metrics() -> None:
    assert {
        "pitch.std_dev_semitones",
        "formants.f4_median",
        "formants.formant_ceiling_hz",
        "formants.formant_dispersion_hz",
        "formants.vtl_cm",
        "intensity.mean_db",
        "voice_quality.raw_h1_h2_db",
        "voice_quality.corrected_h1_h2_db",
        "voice_quality.h1_a3_db",
        "voice_quality.cpps_db",
        "voice_quality.jitter_local_percent",
        "voice_quality.shimmer_local_percent",
        "sibilants.center_of_gravity_hz",
        "sibilants.spread_hz",
        "sibilants.skewness",
        "sibilants.kurtosis",
    }.issubset(METRIC_TOLERANCES)
