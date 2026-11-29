"""Validation of realtime metrics and status DTOs."""

import pytest

from vocal_analyzer.realtime.models import (
    RealtimeFrameMetrics,
    RealtimeInputMetrics,
    RealtimeQualityEstimate,
    RealtimeResonanceEstimate,
    RealtimeRollingMetrics,
    RealtimeSibilantEstimate,
    RealtimeStatus,
)


def test_metrics_reject_unsupported_confidence_label() -> None:
    with pytest.raises(ValueError, match="confidence must be one of"):
        RealtimeFrameMetrics(
            timestamp_s=0.0,
            duration_s=0.020,
            voiced=False,
            confidence="certain",  # type: ignore[arg-type]
        )


def test_rolling_metrics_reject_invalid_percentage_voiced() -> None:
    with pytest.raises(ValueError, match="percentage_voiced"):
        RealtimeRollingMetrics(
            window_duration_s=1.0,
            confidence="low",
            reasons=("trailing_window",),
            percentage_voiced=1.5,
        )


def test_optional_metric_validation_names_the_field() -> None:
    with pytest.raises(ValueError, match="median_f0_hz"):
        RealtimeRollingMetrics(
            window_duration_s=1.0,
            confidence="low",
            median_f0_hz=float("inf"),
        )
    with pytest.raises(ValueError, match="f1_median_hz"):
        RealtimeResonanceEstimate(confidence="low", f1_median_hz=float("inf"))
    with pytest.raises(ValueError, match="f1_median_hz"):
        RealtimeResonanceEstimate.from_dict(
            {
                "confidence": "low",
                "reasons": [],
                "f1_median_hz": "not-a-number",
                "f2_median_hz": None,
                "f3_median_hz": None,
                "formant_dispersion_hz": None,
            }
        )


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"analysis_latency_ms": -1.0}, "analysis_latency_ms"),
        ({"queue_depth": -1}, "queue_depth"),
        ({"dropped_packets": -1}, "dropped_packets"),
        ({"dropped_samples": -1}, "dropped_samples"),
        ({"reasons": ("not_a_reason",)}, "reason codes"),
    ],
)
def test_status_rejects_invalid_transport_invariants(kwargs: dict, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        RealtimeStatus(**kwargs)


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"segment_count": -1}, "segment_count"),
        ({"total_duration_s": -0.1}, "total_duration_s"),
        ({"center_of_gravity_hz": -1.0}, "center_of_gravity_hz"),
        ({"confidence": "certain"}, "confidence"),
        ({"reasons": ("not_a_reason",)}, "reason codes"),
    ],
)
def test_sibilant_estimate_rejects_invalid_invariants(kwargs: dict, message: str) -> None:
    params = {"confidence": "low"}
    params.update(kwargs)
    with pytest.raises(ValueError, match=message):
        RealtimeSibilantEstimate(**params)


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"periodicity": 1.1}, "periodicity"),
        ({"periodicity": -0.1}, "periodicity"),
        ({"brightness": -1.0}, "brightness"),
        ({"spectral_slope_db_per_octave": float("inf")}, "spectral_slope_db_per_octave"),
        ({"confidence": "certain"}, "confidence"),
        ({"reasons": ("not_a_reason",)}, "reason codes"),
    ],
)
def test_quality_estimate_rejects_invalid_invariants(kwargs: dict, message: str) -> None:
    params = {"confidence": "low"}
    params.update(kwargs)
    with pytest.raises(ValueError, match=message):
        RealtimeQualityEstimate(**params)


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"f1_median_hz": -1.0}, "f1_median_hz"),
        ({"f2_median_hz": -1.0}, "f2_median_hz"),
        ({"f3_median_hz": -1.0}, "f3_median_hz"),
        ({"formant_dispersion_hz": -1.0}, "formant_dispersion_hz"),
        ({"confidence": "certain"}, "confidence"),
        ({"reasons": ("not_a_reason",)}, "reason codes"),
    ],
)
def test_resonance_estimate_rejects_invalid_invariants(kwargs: dict, message: str) -> None:
    params = {"confidence": "low"}
    params.update(kwargs)
    with pytest.raises(ValueError, match=message):
        RealtimeResonanceEstimate(**params)


def test_metrics_reject_unknown_reason_code() -> None:
    with pytest.raises(ValueError, match="reason codes must be one of"):
        RealtimeRollingMetrics(
            window_duration_s=1.0,
            confidence="unavailable",
            reasons=("unknown",),  # type: ignore[arg-type]
        )


def test_input_metrics_reject_invalid_probability() -> None:
    with pytest.raises(ValueError, match="clipping_fraction"):
        RealtimeInputMetrics(
            sample_count=320,
            duration_s=0.020,
            rms=0.1,
            peak=0.9,
            clipping_fraction=1.5,
        )


@pytest.mark.parametrize("window_duration_s", [0.0, -1.0])
def test_rolling_metrics_reject_non_positive_window_duration(
    window_duration_s: float,
) -> None:
    with pytest.raises(ValueError, match="window_duration_s"):
        RealtimeRollingMetrics(
            window_duration_s=window_duration_s,
            confidence="low",
        )
