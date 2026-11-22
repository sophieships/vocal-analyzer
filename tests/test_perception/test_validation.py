"""Tests for grouped perceptual validation helpers."""

from __future__ import annotations

import numpy as np
import pytest

import vocal_analyzer.perception.validation as validation_module
from vocal_analyzer.perception.validation import (
    VALIDATION_SCHEMA_VERSION,
    RegressionScore,
    TargetRegressionMetrics,
    cross_validate_ridge,
    grouped_k_fold_indices,
    grouped_train_test_split,
    held_out_ridge_score,
    score_predictions,
)


def _metric(target_name: str, r2: float, mae: float) -> TargetRegressionMetrics:
    return TargetRegressionMetrics(
        target_name=target_name,
        r2=r2,
        mae=mae,
        r2_ci_low=float("nan"),
        r2_ci_high=float("nan"),
        mae_ci_low=mae,
        mae_ci_high=mae,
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
    targets = np.column_stack(
        [
            3.0 + 1.5 * x0 - 0.25 * x1,
            -4.0 + 0.1 * x0 + 2.0 * x1,
        ]
    )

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


def _synthetic_grouped_regression(
    n_speakers: int = 12,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    speaker_ids = np.repeat([f"speaker-{idx:02d}" for idx in range(n_speakers)], 2)
    x0 = np.arange(speaker_ids.size, dtype=np.float64)
    x1 = np.sin(x0 / 4.0)
    features = np.column_stack([x0, x1])
    targets = np.column_stack(
        [
            3.0 + 1.5 * x0 - 0.25 * x1,
            -4.0 + 0.1 * x0 + 2.0 * x1,
        ]
    )
    return features, targets, speaker_ids


def test_cross_validate_ridge_raises_when_a_fold_skips_a_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Regression guard: a fold generator that drops a held-out row leaves that
    # preallocated prediction uninitialized. Coverage tracking must raise before
    # scoring rather than silently scoring garbage memory.
    features, targets, speaker_ids = _synthetic_grouped_regression()

    def fold_generator_skipping_last_row(*args: object, **kwargs: object):
        honest_folds = grouped_k_fold_indices(*args, **kwargs)
        skipped_row = features.shape[0] - 1
        trimmed_folds = []
        for train_indices, test_indices in honest_folds:
            trimmed_folds.append(
                (
                    train_indices,
                    test_indices[test_indices != skipped_row].astype(np.int64),
                )
            )
        return tuple(trimmed_folds)

    monkeypatch.setattr(
        validation_module,
        "grouped_k_fold_indices",
        fold_generator_skipping_last_row,
    )

    with pytest.raises(ValueError, match="predict every held-out row exactly once"):
        cross_validate_ridge(
            features,
            targets,
            groups=speaker_ids,
            feature_names=("x0", "x1"),
            target_names=("severity", "roughness"),
            n_splits=4,
            alpha=1e-9,
            bootstrap_iterations=10,
            random_seed=3,
        )


def test_cross_validate_ridge_raises_when_a_fold_repredicts_a_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The complementary failure: a fold generator that places a row in two
    # held-out folds overwrites an already-scored prediction. Coverage tracking
    # flags rows predicted more than once.
    features, targets, speaker_ids = _synthetic_grouped_regression()

    def fold_generator_duplicating_first_row(*args: object, **kwargs: object):
        honest_folds = list(grouped_k_fold_indices(*args, **kwargs))
        _, first_test = honest_folds[0]
        honest_folds[1] = (
            honest_folds[1][0],
            np.append(honest_folds[1][1], first_test[0]).astype(np.int64),
        )
        return tuple(honest_folds)

    monkeypatch.setattr(
        validation_module,
        "grouped_k_fold_indices",
        fold_generator_duplicating_first_row,
    )

    with pytest.raises(ValueError, match="predicted more than once"):
        cross_validate_ridge(
            features,
            targets,
            groups=speaker_ids,
            feature_names=("x0", "x1"),
            target_names=("severity", "roughness"),
            n_splits=4,
            alpha=1e-9,
            bootstrap_iterations=10,
            random_seed=3,
        )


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


def test_score_predictions_constant_target_reports_unavailable_r2() -> None:
    # A constant target has zero variance, so R2 is undefined and represented
    # as NaN per target rather than silently coerced to a number.
    score = score_predictions(
        [[5.0], [5.0], [5.0], [5.0]],
        [[5.1], [4.9], [5.2], [4.8]],
        target_names=("severity",),
        bootstrap_iterations=50,
        random_seed=0,
    )

    metric = score.target_metrics[0]
    assert np.isnan(metric.r2)
    # Bootstrap resamples of a constant target are also undefined, so the R2 CI
    # is NaN while the MAE CI remains finite.
    assert np.isnan(metric.r2_ci_low)
    assert np.isnan(metric.r2_ci_high)
    assert np.isfinite(metric.mae_ci_low)
    assert np.isfinite(metric.mae_ci_high)


def test_regression_score_macro_aggregates_over_valid_targets() -> None:
    # Macro aggregation ignores an unavailable (NaN) target R2 and averages the
    # remaining valid scores.
    score = RegressionScore(
        target_metrics=(
            _metric("a", r2=0.8, mae=0.5),
            _metric("b", r2=float("nan"), mae=0.7),
        ),
        n_samples=10,
    )

    assert score.macro_r2 == pytest.approx(0.8)
    assert score.macro_mae == pytest.approx(0.6)


def test_regression_score_macro_r2_fails_when_no_valid_target_scores() -> None:
    # With every target R2 unavailable, a macro score would be computed from no
    # valid target scores, which must fail loudly rather than silently report.
    score = RegressionScore(
        target_metrics=(
            _metric("a", r2=float("nan"), mae=0.5),
            _metric("b", r2=float("nan"), mae=0.7),
        ),
        n_samples=10,
    )

    with pytest.raises(ValueError, match="no valid target R2 scores"):
        _ = score.macro_r2
    with pytest.raises(ValueError, match="no valid target R2 scores"):
        score.to_dict()


def test_regression_score_macro_mae_fails_when_no_valid_target_scores() -> None:
    # The shared aggregator is parameterized by metric label, so the MAE failure
    # path must report MAE (not R2) when no valid MAE scores are available.
    score = RegressionScore(
        target_metrics=(
            _metric("a", r2=0.5, mae=float("nan")),
            _metric("b", r2=0.7, mae=float("nan")),
        ),
        n_samples=10,
    )

    with pytest.raises(ValueError, match="no valid target MAE scores"):
        _ = score.macro_mae


_GROUPS = ["a", "a", "b", "b", "c", "c"]


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (lambda: grouped_train_test_split(["a", "a"]), "At least two groups are required"),
        (
            lambda: grouped_train_test_split(_GROUPS, test_fraction=1.0),
            "test_fraction must be between 0 and 1",
        ),
        (lambda: grouped_k_fold_indices(_GROUPS, n_splits=1), "n_splits must be at least 2"),
        (
            lambda: grouped_k_fold_indices(_GROUPS, n_splits=4),
            "n_splits cannot exceed the number of unique groups",
        ),
        (lambda: grouped_k_fold_indices([["a"], ["b"]]), "groups must be a 1D array"),
        (lambda: grouped_k_fold_indices([]), "groups must not be empty"),
        (
            lambda: score_predictions([[1.0, 2.0]], [[1.0, 2.0]], target_names=("x",)),
            "target_names length must match target columns",
        ),
        (
            lambda: score_predictions(np.empty((0, 1)), np.empty((0, 1)), target_names=("x",)),
            "At least one held-out sample is required",
        ),
        (
            lambda: score_predictions([1.0, np.nan], [1.0, 2.0], target_names=("x",)),
            "Scores require finite truth and predictions",
        ),
        (
            lambda: score_predictions(np.ones((1, 1, 1)), np.ones((1, 1, 1)), target_names=("x",)),
            "targets must be a 2D array",
        ),
        (
            lambda: held_out_ridge_score(
                [1.0, 2.0, 3.0], [1.0], groups=["a"], feature_names=("f", "g"), target_names=("x",)
            ),
            "1D features length must match feature_names",
        ),
        (
            lambda: held_out_ridge_score(
                np.ones((2, 2, 1)),
                [1.0, 2.0],
                groups=["a", "b"],
                feature_names=("f", "g"),
                target_names=("x",),
            ),
            "features must be a 2D array",
        ),
        (
            lambda: held_out_ridge_score(
                np.ones((2, 3)),
                [1.0, 2.0],
                groups=["a", "b"],
                feature_names=("f", "g"),
                target_names=("x",),
            ),
            "features column count must match feature_names",
        ),
        (
            lambda: cross_validate_ridge(
                np.ones((3, 1)),
                [1.0, 2.0],
                groups=["a", "b", "c"],
                feature_names=("f",),
                target_names=("x",),
            ),
            "features and targets must have the same row count",
        ),
        (
            lambda: cross_validate_ridge(
                np.ones((2, 1)),
                [1.0, 2.0],
                groups=["a", "b", "c"],
                feature_names=("f",),
                target_names=("x",),
            ),
            "groups length must match row count",
        ),
        (
            lambda: RegressionScore((_metric("x", 0.5, 1.0),), 1, schema_version="v0"),
            "Unsupported validation schema 'v0'",
        ),
        (lambda: RegressionScore((_metric("x", 0.5, 1.0),), 0), "n_samples must be positive"),
        (lambda: RegressionScore((), 1), "target_metrics must not be empty"),
    ],
)
def test_validation_refuses_inputs_it_cannot_score(call, message: str) -> None:
    with pytest.raises(ValueError) as refused:
        call()

    assert str(refused.value).startswith(message)


def test_a_cross_validation_report_refuses_unusable_settings() -> None:
    score = RegressionScore((_metric("x", 0.5, 1.0),), 4)
    for settings, message in (
        ({"n_splits": 1, "alpha": 1.0, "groups": ("a",)}, "n_splits must be at least 2"),
        ({"n_splits": 2, "alpha": -0.1, "groups": ("a",)}, "alpha must be non-negative"),
        ({"n_splits": 2, "alpha": 1.0, "groups": ()}, "groups must not be empty"),
        (
            {"n_splits": 2, "alpha": 1.0, "groups": ("a",), "schema_version": "v0"},
            "Unsupported validation schema 'v0'",
        ),
    ):
        with pytest.raises(ValueError, match=message):
            validation_module.CrossValidationReport(score=score, **settings)


def test_score_predictions_reports_the_mean_absolute_error() -> None:
    score = score_predictions(
        [1.0, 2.0, 3.0],
        [2.0, 2.0, 5.0],
        target_names=("severity",),
        bootstrap_iterations=0,
    )

    metric = score.target_metrics[0]
    assert metric.mae == pytest.approx(1.0)
    assert metric.r2 == pytest.approx(-1.5)
    assert score.macro_mae == pytest.approx(1.0)


def test_regression_score_serializes_each_target_with_its_metrics() -> None:
    score = score_predictions(
        [[1.0, 0.0], [2.0, 0.0], [3.0, 3.0]],
        [[2.0, 0.0], [2.0, 1.0], [5.0, 3.0]],
        target_names=("severity", "breathiness"),
        bootstrap_iterations=0,
    )

    assert score.to_dict()["target_metrics"] == [
        {
            "target_name": "severity",
            "r2": pytest.approx(-1.5),
            "mae": pytest.approx(1.0),
            "r2_ci_low": pytest.approx(-1.5),
            "r2_ci_high": pytest.approx(-1.5),
            "mae_ci_low": pytest.approx(1.0),
            "mae_ci_high": pytest.approx(1.0),
        },
        {
            "target_name": "breathiness",
            "r2": pytest.approx(5.0 / 6.0),
            "mae": pytest.approx(1.0 / 3.0),
            "r2_ci_low": pytest.approx(5.0 / 6.0),
            "r2_ci_high": pytest.approx(5.0 / 6.0),
            "mae_ci_low": pytest.approx(1.0 / 3.0),
            "mae_ci_high": pytest.approx(1.0 / 3.0),
        },
    ]
