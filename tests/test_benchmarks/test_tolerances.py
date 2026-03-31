from __future__ import annotations

from benchmarks.tolerances import MetricTolerance


def test_allowed_delta_prefers_larger_of_absolute_and_relative() -> None:
    tolerance = MetricTolerance(absolute=5.0, relative=0.1)

    assert tolerance.allowed_delta(20.0) == 5.0
    assert tolerance.allowed_delta(100.0) == 10.0
