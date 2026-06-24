"""Tests for deterministic perceptual feature export."""

from __future__ import annotations

import json
import math
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.perception.features import (
    FEATURE_NAMES,
    FEATURE_SCHEMA_VERSION,
    FeatureVector,
    _coerce_feature_value,
    export_feature_vector,
)

FIXTURE = Path("tests/fixtures/perception_analysis_result.json")


def test_feature_vector_matches_committed_golden_fixture() -> None:
    result = AnalysisResult.from_dict(json.loads(FIXTURE.read_text()))

    vector = export_feature_vector(result)

    assert vector.schema_version == FEATURE_SCHEMA_VERSION
    assert vector.names == FEATURE_NAMES
    np.testing.assert_allclose(
        vector.as_array(),
        np.asarray(
            [
                180.0,
                178.5,
                140.0,
                220.0,
                20.0,
                80.0,
                0.82,
                2.1,
                150.0,
                165.0,
                195.0,
                215.0,
                30.0,
                0.111,
                18.4,
                4.8,
                3.9,
                2.7,
                -0.5,
                12.3,
                0.42,
                3.1,
                -4.0,
                8.2,
                -10.5,
                550.0,
                1650.0,
                2800.0,
                3600.0,
                1125.0,
                15.56,
                100.0,
                570.0,
                1725.0,
                2820.0,
                6.0,
                3.0,
                0.88,
                -12.2,
            ],
            dtype=np.float64,
        ),
    )


def test_feature_vector_serializes_schema_and_order() -> None:
    result = AnalysisResult.from_dict(json.loads(FIXTURE.read_text()))
    vector = export_feature_vector(result)

    restored = FeatureVector.from_dict(vector.to_dict())

    assert restored.schema_version == FEATURE_SCHEMA_VERSION
    assert restored.names == FEATURE_NAMES
    np.testing.assert_allclose(restored.as_array(), vector.as_array())


def test_feature_vector_does_not_export_suppressed_raw_h1_h2() -> None:
    result = AnalysisResult.from_dict(json.loads(FIXTURE.read_text()))
    voice_quality = result.voice_quality
    assert voice_quality is not None
    result.voice_quality = replace(
        voice_quality,
        raw_h1_h2_suppressed_at_high_f0=True,
        preferred_metric=None,
    )

    vector = export_feature_vector(result)

    raw_h1_h2_index = FEATURE_NAMES.index("voice_raw_h1_h2_db")
    assert np.isnan(vector.as_array()[raw_h1_h2_index])


@pytest.mark.parametrize("value", [True, False])
def test_coerce_feature_value_rejects_booleans(value: bool) -> None:
    # Booleans are subclasses of int but feature vectors are acoustic numeric
    # values, so they must be rejected rather than coerced to 0.0/1.0.
    with pytest.raises(ValueError, match="Unsupported feature value"):
        _coerce_feature_value(value)


def test_coerce_feature_value_preserves_int_and_float() -> None:
    assert _coerce_feature_value(3) == 3.0
    assert _coerce_feature_value(2.5) == 2.5
    assert _coerce_feature_value(-7) == -7.0


def test_coerce_feature_value_keeps_explicit_missing_as_nan() -> None:
    assert math.isnan(_coerce_feature_value(None))
    assert math.isnan(_coerce_feature_value("nan"))
    assert math.isnan(_coerce_feature_value("NaN"))


def test_feature_vector_from_dict_rejects_boolean_value() -> None:
    # Issue #284 names from_dict specifically: a boolean anywhere in the
    # serialized values must be rejected end-to-end, not coerced to 0.0/1.0.
    payload = {
        "schema_version": FEATURE_SCHEMA_VERSION,
        "names": list(FEATURE_NAMES),
        "values": [0.0] * len(FEATURE_NAMES),
    }
    payload["values"][3] = True

    with pytest.raises(ValueError, match="Unsupported feature value"):
        FeatureVector.from_dict(payload)
