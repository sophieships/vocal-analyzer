"""Tests for grouped perceptual validation helpers."""

from __future__ import annotations

import numpy as np
import pytest

from vocal_analyzer.perception.validation import (
    VALIDATION_SCHEMA_VERSION,
    cross_validate_ridge,
    grouped_k_fold_indices,
    grouped_train_test_split,
    held_out_ridge_score,
    score_predictions,
)


def test_grouped_k_fold_indices_prevent_speaker_leakage() -> None:
    groups = np.asarray(["a", "a", "b", "b", "c", "c", "d", "d"])

    folds = grouped_k_fold_indices(groups, n_splits=4, random_seed=42)

    assert len(folds) == 4
    for train_indices, test_indices in folds:
        train_groups = set(groups[train_indices])
        test_groups = set(groups[test_indices])
        assert train_groups.isdisjoint(test_groups)
        assert test_indices.size == 2


def test_grouped_train_test_split_prevents_speaker_leakage() -> None:
    groups = np.asarray(["a", "a", "b", "b", "c", "c", "d", "d", "e", "e"])

    train_indices, test_indices = grouped_train_test_split(
        groups,
        test_fraction=0.4,
        random_seed=7,
    )

    assert train_indices.size == 6
    assert test_indices.size == 4
    assert set(groups[train_indices]).isdisjoint(set(groups[test_indices]))


@pytest.mark.parametrize(
    "groups",
    [
        ["speaker-a", ""],
        ["speaker-a", "   "],
        ["speaker-a", None],
        ["speaker-a", 12],
    ],
)
def test_grouped_splits_reject_invalid_group_ids(groups: list[object]) -> None:
    with pytest.raises(ValueError, match="non-empty string speaker IDs"):
        grouped_train_test_split(groups)


def test_cross_validate_ridge_recovers_known_grouped_synthetic_regression() -> None:
    speaker_ids = np.repeat([f"speaker-{idx:02d}" for idx in range(12)], 2)
    x0 = np.arange(speaker_ids.size, dtype=np.float64)
    x1 = np.sin(x0 / 4.0)
    features = np.column_stack([x0, x1])
    targets = np.column_stack([
        3.0 + 1.5 * x0 - 0.25 * x1,
        -4.0 + 0.1 * x0 + 2.0 * x1,
    ])

    report = cross_validate_ridge(
        features,
        targets,
        groups=speaker_ids,
        feature_names=("x0", "x1"),
        target_names=("severity", "roughness"),
        n_splits=4,
        alpha=1e-9,
        bootstrap_iterations=25,
        random_seed=3,
    )

    assert report.schema_version == VALIDATION_SCHEMA_VERSION
    assert report.n_splits == 4
    assert report.score.n_samples == speaker_ids.size
    assert report.score.macro_r2 > 0.999
    assert report.score.macro_mae < 1e-5


def test_held_out_ridge_score_uses_grouped_holdout() -> None:
    speaker_ids = np.repeat([f"speaker-{idx:02d}" for idx in range(8)], 3)
    x0 = np.linspace(0.0, 1.0, speaker_ids.size)
    x1 = np.linspace(2.0, 3.0, speaker_ids.size)
    features = np.column_stack([x0, x1])
    targets = 2.0 + x0 - x1

    score = held_out_ridge_score(
        features,
        targets,
        groups=speaker_ids,
        feature_names=("x0", "x1"),
        target_names=("severity",),
        test_fraction=0.25,
        alpha=0.01,
        bootstrap_iterations=10,
        random_seed=4,
    )

    assert score.n_samples == 6
    assert score.target_metrics[0].mae < 0.05


def test_score_predictions_rejects_shape_mismatch() -> None:
    with pytest.raises(ValueError, match="same shape"):
        score_predictions(
            [[1.0], [2.0]],
            [[1.0]],
            target_names=("severity",),
        )
