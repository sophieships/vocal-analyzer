"""Tests for the cosine_similarity helper."""

from __future__ import annotations

import numpy as np
import pytest

from vocal_analyzer.engine.neural.speaker_similarity import cosine_similarity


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
