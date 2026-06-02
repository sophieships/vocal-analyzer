"""Tests for grouped perceptual validation helpers."""

from __future__ import annotations

import numpy as np
import pytest

from vocal_analyzer.perception.validation import (
    RATER_GROUP_CIS,
    RATER_GROUP_TRANS_NONBINARY,
    VALIDATION_SCHEMA_VERSION,
    cross_validate_ridge,
    cross_validate_ridge_by_rater_group,
    grouped_k_fold_indices,
    grouped_train_test_split,
    held_out_ridge_score,
    normalize_rater_group,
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


def test_normalize_rater_group_collapses_trans_nonbinary_cohort() -> None:
    assert normalize_rater_group("cis") == RATER_GROUP_CIS
    assert normalize_rater_group("trans") == RATER_GROUP_TRANS_NONBINARY
    assert normalize_rater_group("non-binary") == RATER_GROUP_TRANS_NONBINARY
    assert normalize_rater_group("prefer_not_to_say") == "unspecified"
    assert normalize_rater_group("rare free text cohort") == "unspecified"
    assert normalize_rater_group(None) == "unspecified"


def test_cross_validate_ridge_by_rater_group_scores_cohorts_separately() -> None:
    speaker_ids: list[str] = []
    rater_groups: list[str] = []
    features: list[tuple[float, float]] = []
    targets: list[float] = []
    for speaker_index in range(12):
        x0 = float(speaker_index)
        x1 = float(np.sin(speaker_index / 3.0))
        for rater_group, intercept, slope in [
            ("cis", 5.0, 1.2),
            ("trans", 8.0, 1.5),
        ]:
            speaker_ids.append(f"speaker-{speaker_index:02d}")
            rater_groups.append(rater_group)
            features.append((x0, x1))
            targets.append(intercept + slope * x0 - 0.2 * x1)

    report = cross_validate_ridge_by_rater_group(
        np.asarray(features, dtype=np.float64),
        np.asarray(targets, dtype=np.float64),
        speaker_groups=speaker_ids,
        rater_groups=rater_groups,
        feature_names=("x0", "x1"),
        target_names=("perceived_femininity",),
        n_splits=4,
        alpha=1e-9,
        bootstrap_iterations=10,
        random_seed=9,
    )

    assert report.schema_version == VALIDATION_SCHEMA_VERSION
    assert report.pooled.score.macro_mae < 2.5
    assert {score.rater_group for score in report.rater_group_scores} == {
        RATER_GROUP_CIS,
        RATER_GROUP_TRANS_NONBINARY,
    }
    assert report.skipped_groups == ()
    for group_score in report.rater_group_scores:
        assert group_score.n_speaker_groups == 12
        assert group_score.cross_validation.score.macro_mae < 1e-5


def test_cross_validate_ridge_by_rater_group_skips_undersized_group() -> None:
    speaker_ids = ["a", "b", "c", "d", "a", "b"]
    rater_groups = ["cis", "cis", "cis", "cis", "trans", "trans"]
    features = np.asarray([[float(idx), 1.0] for idx in range(len(speaker_ids))])
    targets = np.asarray([float(idx) for idx in range(len(speaker_ids))])

    report = cross_validate_ridge_by_rater_group(
        features,
        targets,
        speaker_groups=speaker_ids,
        rater_groups=rater_groups,
        feature_names=("x0", "x1"),
        target_names=("perceived_femininity",),
        n_splits=3,
        alpha=0.1,
        bootstrap_iterations=5,
        random_seed=1,
    )

    assert [group.rater_group for group in report.skipped_groups] == [
        RATER_GROUP_TRANS_NONBINARY
    ]
    assert report.skipped_groups[0].reason == "insufficient_speaker_groups_for_requested_splits"
    assert report.skipped_groups[0].n_samples == 2
    assert report.skipped_groups[0].n_speaker_groups == 2
