"""Tests for deterministic perceptual feature export."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import numpy as np

from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.perception.features import (
    FEATURE_NAMES,
    FEATURE_SCHEMA_VERSION,
    FeatureVector,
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
        np.asarray([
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
        ], dtype=np.float64),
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
