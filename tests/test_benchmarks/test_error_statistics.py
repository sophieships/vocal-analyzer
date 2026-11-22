from __future__ import annotations

import pytest

from benchmarks.validation_report import error_statistics


def test_error_statistics_summarize_signed_differences() -> None:
    statistics = error_statistics([1.0, -4.0, 2.0, 1.0])

    assert statistics == {
        "bias": 0.0,
        "mae": 2.0,
        "median_absolute_error": 1.5,
        "rmse": pytest.approx(5.5**0.5),
        "max_abs_error": 4.0,
    }
