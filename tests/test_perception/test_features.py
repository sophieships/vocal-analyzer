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
                20.0,
                570.0,
                1725.0,
                2820.0,
                1.2,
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


def test_pitch_range_feature_retains_the_extrema_span() -> None:
    result = AnalysisResult.from_dict(json.loads(FIXTURE.read_text()))
    result.pitch.min = 120.1
    result.pitch.max = 235.3
    result.pitch.range = 65.0
    result.analysis_method_version = {"pitch.range": "2"}

    vector = export_feature_vector(result)

    assert vector.values[vector.names.index("pitch_range_hz")] == 115.2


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


def test_coerce_feature_value_keeps_explicit_missing_as_nan() -> None:
    assert math.isnan(_coerce_feature_value(None))
    assert math.isnan(_coerce_feature_value("nan"))
    assert math.isnan(_coerce_feature_value("NaN"))


def test_feature_vector_from_dict_rejects_boolean_value() -> None:
    # For from_dict specifically, a boolean anywhere in the
    # serialized values must be rejected end-to-end, not coerced to 0.0/1.0.
    payload = {
        "schema_version": FEATURE_SCHEMA_VERSION,
        "names": list(FEATURE_NAMES),
        "values": [0.0] * len(FEATURE_NAMES),
    }
    payload["values"][3] = True

    with pytest.raises(ValueError, match="Unsupported feature value"):
        FeatureVector.from_dict(payload)


def test_feature_vector_reports_counts_per_second_of_recording() -> None:
    result = AnalysisResult.from_dict(json.loads(FIXTURE.read_text()))
    longer = AnalysisResult.from_dict(json.loads(FIXTURE.read_text()))
    longer.audio_info = replace(longer.audio_info, duration_seconds=50.0)
    assert longer.formants.whole_recording is not None
    assert longer.formants.per_vowel is not None and longer.formants.per_vowel.evidence is not None
    longer.formants.whole_recording = replace(
        longer.formants.whole_recording, num_voiced_frames=1000
    )
    longer.formants.per_vowel.evidence = replace(
        longer.formants.per_vowel.evidence, segment_count=60
    )

    short_values = dict(zip(FEATURE_NAMES, export_feature_vector(result).values, strict=True))
    long_values = dict(zip(FEATURE_NAMES, export_feature_vector(longer).values, strict=True))

    assert long_values["whole_voiced_frames_per_second"] == 20.0
    assert long_values["per_vowel_segments_per_second"] == 1.2
    assert long_values == short_values


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"schema_version": "perception-features-v0"}, "Unsupported feature schema"),
        ({"names": [*FEATURE_NAMES[1:], FEATURE_NAMES[0]]}, "names must match FEATURE_NAMES"),
        ({"values": [0.0] * (len(FEATURE_NAMES) - 1)}, "values length must match"),
    ],
)
def test_feature_vector_from_dict_refuses_a_vector_from_another_layout(
    change: dict[str, object], message: str
) -> None:
    payload: dict[str, object] = {
        "schema_version": FEATURE_SCHEMA_VERSION,
        "names": list(FEATURE_NAMES),
        "values": [0.0] * len(FEATURE_NAMES),
        **change,
    }

    with pytest.raises(ValueError, match=message):
        FeatureVector.from_dict(payload)
