"""The optional-field deserializers results.py reads stored payloads with."""

from __future__ import annotations

from vocal_analyzer.models.coercion import (
    deserialize_optional_finite,
    deserialize_optional_positive,
)


def test_deserialize_optional_positive_normalizes_sentinels() -> None:
    assert deserialize_optional_positive(None) is None
    assert deserialize_optional_positive(0.0) is None
    assert deserialize_optional_positive(-5.0) is None
    assert deserialize_optional_positive(5250.0) == 5250.0


def test_deserialize_optional_finite_normalizes_non_finite_values() -> None:
    assert deserialize_optional_finite(None) is None
    assert deserialize_optional_finite(float("nan")) is None
    assert deserialize_optional_finite(float("inf")) is None
    assert deserialize_optional_finite(float("-inf")) is None
    assert deserialize_optional_finite(-2.5) == -2.5
