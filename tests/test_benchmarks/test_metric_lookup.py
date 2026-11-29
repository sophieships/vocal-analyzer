"""All benchmark consumers share numeric leaf and missing-value semantics."""

import pytest

from vocal_analyzer.benchmark_reader.metric_lookup import flatten_numeric_metrics, numeric_metric


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"a": None},
        {"a": True},
        {"a": "2"},
        {"a": float("nan")},
        {"a": float("inf")},
        {"a": {"b": None}},
        {"a": {"b": False}},
    ],
)
def test_unavailable_metric(payload: object) -> None:
    assert numeric_metric(payload, "a.b") is None
    assert flatten_numeric_metrics(payload) == {}


def test_finite_numeric_leaves() -> None:
    payload = {"a": {"b": 0, "c": -2.5}}
    assert numeric_metric(payload, "a.b") == 0.0
    assert flatten_numeric_metrics(payload) == {"a.b": 0.0, "a.c": -2.5}
