"""Tests for cosine similarity and the shared speaker-similarity gate chain."""

from __future__ import annotations

import logging

import numpy as np
import pytest

from vocal_analyzer.engine.neural.manifest import WESPEAKER_VOXCELEB_RESNET34_MANIFEST
from vocal_analyzer.engine.neural.speaker_similarity import (
    SpeakerReference,
    cosine_similarity,
    resolve_speaker_similarity,
)


def test_cosine_similarity_identical_vectors() -> None:
    v = np.array([1.0, 2.0, 3.0])

    assert cosine_similarity(v, v) == pytest.approx(1.0)


def test_cosine_similarity_antipodal_vectors() -> None:
    v = np.array([0.5, -1.0, 2.0])

    assert cosine_similarity(v, -v) == pytest.approx(-1.0)


def test_cosine_similarity_orthogonal_vectors() -> None:
    a = np.array([1.0, 0.0, 0.0])
    b = np.array([0.0, 1.0, 0.0])

    assert cosine_similarity(a, b) == pytest.approx(0.0)


def test_cosine_similarity_scale_invariance() -> None:
    a = np.array([1.0, 2.0, 3.0])
    b = np.array([2.0, 4.0, 6.0])

    assert cosine_similarity(a, b) == pytest.approx(1.0)


def test_cosine_similarity_rounds_to_six_decimals() -> None:
    # Construct a pair with more than six decimals of native precision.
    a = np.array([1.0, 2.0, 3.0])
    b = np.array([4.0, 5.0, 6.0])

    value = cosine_similarity(a, b)

    assert abs(value - round(value, 6)) < 1e-12


def test_cosine_similarity_clamps_above_one() -> None:
    v = np.array([1.0 + 1e-15, 1.0, 1.0])

    score = cosine_similarity(v, v)

    # Self-similarity is exactly 1.0. round(score, 6) forces this with or
    # without the clamp at speaker_similarity.py:53, so the clamp itself is
    # unobservable here; this pins the self-similarity == 1.0 contract.
    assert score == 1.0


def test_cosine_similarity_rejects_zero_vector() -> None:
    a = np.array([1.0, 2.0, 3.0])
    b = np.zeros(3)

    with pytest.raises(ValueError, match="non-zero vectors"):
        cosine_similarity(a, b)


def test_cosine_similarity_rejects_non_finite() -> None:
    a = np.array([1.0, 2.0, float("nan")])
    b = np.array([1.0, 2.0, 3.0])

    with pytest.raises(ValueError, match="must be finite"):
        cosine_similarity(a, b)


def test_cosine_similarity_rejects_shape_mismatch() -> None:
    a = np.array([1.0, 2.0, 3.0])
    b = np.array([1.0, 2.0])

    with pytest.raises(ValueError, match="matching shapes"):
        cosine_similarity(a, b)


def test_cosine_similarity_rejects_multidimensional_input() -> None:
    a = np.eye(3)
    b = np.eye(3)

    with pytest.raises(ValueError, match="1-D vectors"):
        cosine_similarity(a, b)


_MANIFEST = WESPEAKER_VOXCELEB_RESNET34_MANIFEST
_VECTOR = np.array([0.6, 0.8], dtype=np.float32)


def _resolve(**overrides):
    calls: list[str] = []

    def embedding_unavailable():
        calls.append("prerequisite")
        return overrides.get("unavailable")

    def load_reference(name):
        calls.append("reference")
        if "reference" in overrides:
            return overrides["reference"]
        return SpeakerReference(name.lower(), (_VECTOR, _MANIFEST.name, _MANIFEST.version)), None

    def compute_embedding():
        calls.append("embedding")
        return overrides.get("embedding", ((_VECTOR, _MANIFEST.name, _MANIFEST.version), None))

    outcome = resolve_speaker_similarity(
        method=overrides.get("method", "cosine"),
        reference_name=overrides.get("reference_name", "Me"),
        sample_rate_hz=overrides.get("sample_rate_hz", 16_000),
        embedding_unavailable=embedding_unavailable,
        load_reference=load_reference,
        compute_embedding=compute_embedding,
    )
    return outcome, calls


def test_speaker_similarity_compares_when_every_gate_passes() -> None:
    (result, reason), calls = _resolve()
    assert reason is None and result is not None
    assert result.cosine_similarity == pytest.approx(1.0)
    assert result.reference_name == "me"
    assert calls == ["prerequisite", "reference", "embedding"]


@pytest.mark.parametrize(
    ("overrides", "expected_reason", "expected_calls"),
    [
        ({"method": "off"}, "speaker_similarity_disabled", []),
        ({"reference_name": None}, "no_reference", []),
        ({"sample_rate_hz": 8_000}, "sample_rate_below_16khz", []),
        ({"unavailable": "model_not_downloaded"}, "model_not_downloaded", ["prerequisite"]),
        (
            {"reference": (None, "enrollment_not_found")},
            "enrollment_not_found",
            ["prerequisite", "reference"],
        ),
        (
            {"reference": (SpeakerReference("me", (_VECTOR, _MANIFEST.name, "old")), None)},
            "embedding_model_mismatch",
            ["prerequisite", "reference"],
        ),
        (
            {"embedding": (None, "inference_failed")},
            "inference_failed",
            ["prerequisite", "reference", "embedding"],
        ),
    ],
)
def test_speaker_similarity_stops_at_the_first_failed_gate(
    overrides, expected_reason, expected_calls
) -> None:
    (result, reason), calls = _resolve(**overrides)
    assert result is None
    assert reason == expected_reason
    assert calls == expected_calls


def test_speaker_similarity_logs_a_dimension_mismatch(caplog: pytest.LogCaptureFixture) -> None:
    live = (np.ones(3, dtype=np.float32), _MANIFEST.name, _MANIFEST.version)
    with caplog.at_level(logging.ERROR):
        (result, reason), _ = _resolve(embedding=(live, None))
    assert (result, reason) == (None, "embedding_unusable")
    assert "enrolled dim=2, live dim=3" in caplog.text
