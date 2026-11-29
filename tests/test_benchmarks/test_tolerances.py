from __future__ import annotations

import pytest

from vocal_analyzer.benchmark_reader.tolerances import MetricTolerance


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
