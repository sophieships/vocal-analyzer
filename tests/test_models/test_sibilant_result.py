"""Validation and deserialization of saved sibilant metrics."""

import pytest

from vocal_analyzer.models.results import SibilantResult


@pytest.mark.parametrize(
    ("field_name", "bad_value"),
    [
        ("center_of_gravity_hz", float("nan")),
        ("center_of_gravity_hz", 0.0),
        ("spread_hz", float("inf")),
        ("spread_hz", -1.0),
        ("skewness", float("nan")),
        ("kurtosis", float("-inf")),
        ("total_duration_s", 0.0),
        ("total_duration_s", -0.1),
    ],
)
def test_sibilant_result_rejects_invalid_metrics(field_name: str, bad_value: float) -> None:
    kwargs = {
        "center_of_gravity_hz": 7200.0,
        "spread_hz": 900.0,
        "skewness": 0.1,
        "kurtosis": 2.5,
        "segment_count": 2,
        "total_duration_s": 0.2,
    }
    kwargs[field_name] = bad_value

    with pytest.raises(ValueError, match=field_name):
        SibilantResult(**kwargs)


@pytest.mark.parametrize("segment_count", [0, -1])
def test_sibilant_result_rejects_non_positive_segment_count(
    segment_count: int,
) -> None:
    with pytest.raises(ValueError, match="segment_count must be positive"):
        SibilantResult(
            center_of_gravity_hz=7200.0,
            spread_hz=900.0,
            skewness=0.1,
            kurtosis=2.5,
            segment_count=segment_count,
            total_duration_s=0.2,
        )


def test_sibilant_result_rejects_unknown_method() -> None:
    with pytest.raises(ValueError, match="method must be one of"):
        SibilantResult(
            center_of_gravity_hz=7200.0,
            spread_hz=900.0,
            skewness=0.1,
            kurtosis=2.5,
            segment_count=2,
            total_duration_s=0.2,
            method="neural",  # type: ignore[arg-type]
        )


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"center_of_gravity_hz": "bad"},
        {
            "center_of_gravity_hz": 7200.0,
            "spread_hz": 900.0,
            "skewness": 0.1,
            "kurtosis": 2.5,
            "segment_count": 2,
            "total_duration_s": 0.2,
            "method": "neural",
        },
    ],
)
def test_sibilant_result_from_dict_malformed_payload_degrades(
    payload: dict,
) -> None:
    assert SibilantResult.from_dict(payload) is None
