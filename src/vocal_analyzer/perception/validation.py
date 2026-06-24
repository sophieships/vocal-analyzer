"""Grouped validation utilities for perceptual regression models."""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil, isfinite
from typing import Final

import numpy as np
import numpy.typing as npt

from vocal_analyzer.perception.models import RidgeModel

VALIDATION_SCHEMA_VERSION: Final = "perception-validation-v1"
RATER_GROUP_CIS: Final = "cis"
RATER_GROUP_TRANS_NONBINARY: Final = "trans_nonbinary"
RATER_GROUP_UNSPECIFIED: Final = "unspecified"

FloatArray = npt.NDArray[np.float64]
IndexArray = npt.NDArray[np.int64]


@dataclass(frozen=True)
class TargetRegressionMetrics:
    """Held-out regression metrics for one perceptual target."""

    target_name: str
    r2: float
    mae: float
    r2_ci_low: float
    r2_ci_high: float
    mae_ci_low: float
    mae_ci_high: float

    def to_dict(self) -> dict[str, object]:
        return {
            "target_name": self.target_name,
            "r2": self.r2,
            "mae": self.mae,
            "r2_ci_low": self.r2_ci_low,
            "r2_ci_high": self.r2_ci_high,
            "mae_ci_low": self.mae_ci_low,
            "mae_ci_high": self.mae_ci_high,
        }


@dataclass(frozen=True)
class RegressionScore:
    """Multi-target regression score with macro summaries."""

    target_metrics: tuple[TargetRegressionMetrics, ...]
    n_samples: int
    schema_version: str = VALIDATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != VALIDATION_SCHEMA_VERSION:
            raise ValueError(f"Unsupported validation schema {self.schema_version!r}")
        if self.n_samples <= 0:
            raise ValueError("n_samples must be positive")
        if not self.target_metrics:
            raise ValueError("target_metrics must not be empty")

    @property
    def macro_r2(self) -> float:
        return _macro_mean(
            [metric.r2 for metric in self.target_metrics],
            metric_label="R2",
        )

    @property
    def macro_mae(self) -> float:
        return _macro_mean(
            [metric.mae for metric in self.target_metrics],
            metric_label="MAE",
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "n_samples": self.n_samples,
            "macro_r2": self.macro_r2,
            "macro_mae": self.macro_mae,
            "target_metrics": [metric.to_dict() for metric in self.target_metrics],
        }


@dataclass(frozen=True)
class CrossValidationReport:
    """Grouped cross-validation report for one ridge configuration."""

    score: RegressionScore
    n_splits: int
    alpha: float
    groups: tuple[str, ...]
    schema_version: str = VALIDATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != VALIDATION_SCHEMA_VERSION:
            raise ValueError(f"Unsupported validation schema {self.schema_version!r}")
        if self.n_splits < 2:
            raise ValueError("n_splits must be at least 2")
        if self.alpha < 0.0:
            raise ValueError("alpha must be non-negative")
        if not self.groups:
            raise ValueError("groups must not be empty")

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "n_splits": self.n_splits,
            "alpha": self.alpha,
            "groups": list(self.groups),
            "score": self.score.to_dict(),
        }


@dataclass(frozen=True)
class SkippedRaterGroup:
    """A rater group that could not be scored independently."""

    rater_group: str
    reason: str
    n_samples: int
    n_speaker_groups: int

    def to_dict(self) -> dict[str, object]:
        return {
            "rater_group": self.rater_group,
            "reason": self.reason,
            "n_samples": self.n_samples,
            "n_speaker_groups": self.n_speaker_groups,
        }


@dataclass(frozen=True)
class RaterGroupRegressionScore:
    """Grouped regression report for one normalized rater cohort."""

    rater_group: str
    cross_validation: CrossValidationReport
    n_samples: int
    n_speaker_groups: int

    def to_dict(self) -> dict[str, object]:
        return {
            "rater_group": self.rater_group,
            "n_samples": self.n_samples,
            "n_speaker_groups": self.n_speaker_groups,
            "cross_validation": self.cross_validation.to_dict(),
        }


@dataclass(frozen=True)
class RaterGroupValidationReport:
    """Pooled and per-rater-group grouped validation report."""

    pooled: CrossValidationReport
    rater_group_scores: tuple[RaterGroupRegressionScore, ...]
    skipped_groups: tuple[SkippedRaterGroup, ...]
    schema_version: str = VALIDATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != VALIDATION_SCHEMA_VERSION:
            raise ValueError(f"Unsupported validation schema {self.schema_version!r}")

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "pooled": self.pooled.to_dict(),
            "rater_group_scores": [
                group_score.to_dict() for group_score in self.rater_group_scores
            ],
            "skipped_groups": [group.to_dict() for group in self.skipped_groups],
        }


def grouped_train_test_split(
    groups: npt.ArrayLike,
    *,
    test_fraction: float = 0.2,
    random_seed: int = 0,
) -> tuple[IndexArray, IndexArray]:
    """Split row indices so every group appears in only train or test."""
    group_array = _as_group_array(groups)
    unique_groups = np.unique(group_array)
    if unique_groups.size < 2:
        raise ValueError("At least two groups are required for a grouped split")
    if not 0.0 < test_fraction < 1.0:
        raise ValueError("test_fraction must be between 0 and 1")
    shuffled = _shuffled_groups(unique_groups, random_seed)
    test_group_count = min(
        unique_groups.size - 1,
        max(1, ceil(unique_groups.size * test_fraction)),
    )
    test_groups = set(shuffled[:test_group_count])
    train_indices = np.flatnonzero([group not in test_groups for group in group_array])
    test_indices = np.flatnonzero([group in test_groups for group in group_array])
    return train_indices.astype(np.int64), test_indices.astype(np.int64)


def grouped_k_fold_indices(
    groups: npt.ArrayLike,
    *,
    n_splits: int = 5,
    random_seed: int = 0,
) -> tuple[tuple[IndexArray, IndexArray], ...]:
    """Return grouped k-fold train/test row indices with no group leakage."""
    group_array = _as_group_array(groups)
    unique_groups = np.unique(group_array)
    if n_splits < 2:
        raise ValueError("n_splits must be at least 2")
    if unique_groups.size < n_splits:
        raise ValueError("n_splits cannot exceed the number of unique groups")
    shuffled = _shuffled_groups(unique_groups, random_seed)
    group_folds = np.array_split(shuffled, n_splits)
    folds: list[tuple[IndexArray, IndexArray]] = []
    for fold_groups in group_folds:
        test_groups = set(fold_groups)
        test_indices = np.flatnonzero([group in test_groups for group in group_array])
        train_indices = np.flatnonzero([group not in test_groups for group in group_array])
        folds.append(
            (
                train_indices.astype(np.int64),
                test_indices.astype(np.int64),
            )
        )
    return tuple(folds)


def score_predictions(
    y_true: npt.ArrayLike,
    y_pred: npt.ArrayLike,
    *,
    target_names: tuple[str, ...],
    bootstrap_iterations: int = 1000,
    random_seed: int = 0,
) -> RegressionScore:
    """Score held-out predictions with R², MAE, and bootstrap CIs."""
    truth = _as_target_matrix(y_true)
    predictions = _as_target_matrix(y_pred)
    if truth.shape != predictions.shape:
        raise ValueError("y_true and y_pred must have the same shape")
    if truth.shape[1] != len(target_names):
        raise ValueError("target_names length must match target columns")
    if truth.shape[0] == 0:
        raise ValueError("At least one held-out sample is required")
    if not np.isfinite(truth).all() or not np.isfinite(predictions).all():
        raise ValueError("Scores require finite truth and predictions")

    rng = np.random.default_rng(random_seed)
    metrics: list[TargetRegressionMetrics] = []
    for target_index, target_name in enumerate(target_names):
        target_truth = truth[:, target_index]
        target_predictions = predictions[:, target_index]
        r2 = _r2_score(target_truth, target_predictions)
        mae = _mae(target_truth, target_predictions)
        r2_ci, mae_ci = _bootstrap_metric_cis(
            target_truth,
            target_predictions,
            bootstrap_iterations=bootstrap_iterations,
            rng=rng,
        )
        metrics.append(
            TargetRegressionMetrics(
                target_name=target_name,
                r2=r2,
                mae=mae,
                r2_ci_low=r2_ci[0],
                r2_ci_high=r2_ci[1],
                mae_ci_low=mae_ci[0],
                mae_ci_high=mae_ci[1],
            )
        )
    return RegressionScore(target_metrics=tuple(metrics), n_samples=truth.shape[0])


def cross_validate_ridge(
    features: npt.ArrayLike,
    targets: npt.ArrayLike,
    *,
    groups: npt.ArrayLike,
    feature_names: tuple[str, ...],
    target_names: tuple[str, ...],
    n_splits: int = 5,
    alpha: float = 1.0,
    bootstrap_iterations: int = 1000,
    random_seed: int = 0,
) -> CrossValidationReport:
    """Run grouped k-fold ridge validation and score concatenated predictions."""
    x = _as_feature_matrix(features, len(feature_names))
    y = _as_target_matrix(targets)
    group_array = _as_group_array(groups)
    _validate_row_counts(x, y, group_array)
    predictions = np.empty_like(y, dtype=np.float64)
    # ``predictions`` is preallocated with uninitialized memory, so every
    # held-out row must be written exactly once before scoring. A grouped fold
    # generator that skipped (or double-counted) a row would otherwise leak
    # garbage values into the scored predictions; track per-row coverage and
    # fail loudly rather than silently scoring uninitialized rows.
    prediction_counts = np.zeros(y.shape[0], dtype=np.int64)
    folds = grouped_k_fold_indices(
        group_array,
        n_splits=n_splits,
        random_seed=random_seed,
    )
    for train_indices, test_indices in folds:
        model = RidgeModel.train(
            x[train_indices],
            y[train_indices],
            feature_names=feature_names,
            target_names=target_names,
            alpha=alpha,
        )
        predictions[test_indices] = model.predict(x[test_indices])
        prediction_counts[test_indices] += 1
    _assert_full_prediction_coverage(prediction_counts)
    score = score_predictions(
        y,
        predictions,
        target_names=target_names,
        bootstrap_iterations=bootstrap_iterations,
        random_seed=random_seed,
    )
    return CrossValidationReport(
        score=score,
        n_splits=n_splits,
        alpha=alpha,
        groups=tuple(str(group) for group in np.unique(group_array)),
    )


def normalize_rater_group(value: str | None) -> str:
    """Normalize rater cohorts into cis, trans/nonbinary, or unspecified."""
    if value is None:
        return RATER_GROUP_UNSPECIFIED
    normalized = value.strip().lower().replace("-", "_").replace("/", "_")
    if not normalized or normalized == "prefer_not_to_say":
        return RATER_GROUP_UNSPECIFIED
    if normalized == RATER_GROUP_CIS:
        return RATER_GROUP_CIS
    if normalized in {
        "trans",
        "nonbinary",
        "non_binary",
        "nb",
        "trans_nb",
        "trans_nonbinary",
        "trans_non_binary",
    }:
        return RATER_GROUP_TRANS_NONBINARY
    return RATER_GROUP_UNSPECIFIED


def cross_validate_ridge_by_rater_group(
    features: npt.ArrayLike,
    targets: npt.ArrayLike,
    *,
    speaker_groups: npt.ArrayLike,
    rater_groups: npt.ArrayLike,
    feature_names: tuple[str, ...],
    target_names: tuple[str, ...],
    n_splits: int = 5,
    alpha: float = 1.0,
    bootstrap_iterations: int = 1000,
    random_seed: int = 0,
) -> RaterGroupValidationReport:
    """Run pooled and per-rater-group ridge CV with speaker-grouped folds."""
    x = _as_feature_matrix(features, len(feature_names))
    y = _as_target_matrix(targets)
    speaker_array = _as_group_array(speaker_groups)
    rater_array = _as_rater_group_array(rater_groups)
    _validate_row_counts(x, y, speaker_array)
    if rater_array.shape[0] != x.shape[0]:
        raise ValueError("rater_groups length must match row count")

    pooled = cross_validate_ridge(
        x,
        y,
        groups=speaker_array,
        feature_names=feature_names,
        target_names=target_names,
        n_splits=n_splits,
        alpha=alpha,
        bootstrap_iterations=bootstrap_iterations,
        random_seed=random_seed,
    )

    group_scores: list[RaterGroupRegressionScore] = []
    skipped: list[SkippedRaterGroup] = []
    for rater_group in sorted(set(rater_array.tolist())):
        mask = rater_array == rater_group
        group_speakers = speaker_array[mask]
        n_speaker_groups = int(np.unique(group_speakers).size)
        n_samples = int(np.count_nonzero(mask))
        if n_speaker_groups < n_splits:
            skipped.append(
                SkippedRaterGroup(
                    rater_group=str(rater_group),
                    reason="insufficient_speaker_groups_for_requested_splits",
                    n_samples=n_samples,
                    n_speaker_groups=n_speaker_groups,
                )
            )
            continue
        group_scores.append(
            RaterGroupRegressionScore(
                rater_group=str(rater_group),
                cross_validation=cross_validate_ridge(
                    x[mask],
                    y[mask],
                    groups=group_speakers,
                    feature_names=feature_names,
                    target_names=target_names,
                    n_splits=n_splits,
                    alpha=alpha,
                    bootstrap_iterations=bootstrap_iterations,
                    random_seed=random_seed,
                ),
                n_samples=n_samples,
                n_speaker_groups=n_speaker_groups,
            )
        )
    return RaterGroupValidationReport(
        pooled=pooled,
        rater_group_scores=tuple(group_scores),
        skipped_groups=tuple(skipped),
    )


def held_out_ridge_score(
    features: npt.ArrayLike,
    targets: npt.ArrayLike,
    *,
    groups: npt.ArrayLike,
    feature_names: tuple[str, ...],
    target_names: tuple[str, ...],
    test_fraction: float = 0.2,
    alpha: float = 1.0,
    bootstrap_iterations: int = 1000,
    random_seed: int = 0,
) -> RegressionScore:
    """Train ridge on grouped train rows and score a grouped held-out split."""
    x = _as_feature_matrix(features, len(feature_names))
    y = _as_target_matrix(targets)
    group_array = _as_group_array(groups)
    _validate_row_counts(x, y, group_array)
    train_indices, test_indices = grouped_train_test_split(
        group_array,
        test_fraction=test_fraction,
        random_seed=random_seed,
    )
    model = RidgeModel.train(
        x[train_indices],
        y[train_indices],
        feature_names=feature_names,
        target_names=target_names,
        alpha=alpha,
    )
    return score_predictions(
        y[test_indices],
        model.predict(x[test_indices]),
        target_names=target_names,
        bootstrap_iterations=bootstrap_iterations,
        random_seed=random_seed,
    )


def _macro_mean(target_scores: list[float], *, metric_label: str) -> float:
    """Average finite per-target scores, failing loudly when none are valid.

    Per-target metrics may legitimately be unavailable (for example a
    constant-target R2 is NaN). Macro aggregation skips those unavailable
    scores, but a macro value computed from *no* valid target scores would
    silently misrepresent the model and must instead raise.
    """
    valid_scores = [score for score in target_scores if isfinite(score)]
    if not valid_scores:
        raise ValueError(
            f"Cannot compute macro {metric_label}: no valid target "
            f"{metric_label} scores were available across targets"
        )
    return float(np.mean(valid_scores))


def _as_group_array(groups: npt.ArrayLike) -> npt.NDArray[np.str_]:
    array = np.asarray(groups, dtype=object)
    if array.ndim != 1:
        raise ValueError("groups must be a 1D array")
    if array.size == 0:
        raise ValueError("groups must not be empty")
    normalized: list[str] = []
    for value in array:
        if not isinstance(value, str):
            raise ValueError("groups must contain non-empty string speaker IDs")
        group_id = value.strip()
        if not group_id:
            raise ValueError("groups must contain non-empty string speaker IDs")
        normalized.append(group_id)
    return np.asarray(normalized, dtype=str)


def _as_rater_group_array(groups: npt.ArrayLike) -> npt.NDArray[np.str_]:
    array = np.asarray(groups, dtype=object)
    if array.ndim != 1:
        raise ValueError("rater_groups must be a 1D array")
    if array.size == 0:
        raise ValueError("rater_groups must not be empty")
    normalized: list[str] = []
    for value in array:
        if value is None:
            normalized.append(RATER_GROUP_UNSPECIFIED)
            continue
        if not isinstance(value, str):
            raise ValueError("rater_groups must contain strings or None")
        normalized.append(normalize_rater_group(value))
    return np.asarray(normalized, dtype=str)


def _as_feature_matrix(values: npt.ArrayLike, n_features: int) -> FloatArray:
    array = np.asarray(values, dtype=np.float64)
    if array.ndim == 1:
        if array.shape[0] != n_features:
            raise ValueError("1D features length must match feature_names")
        array = array.reshape(1, -1)
    if array.ndim != 2:
        raise ValueError("features must be a 2D array")
    if array.shape[1] != n_features:
        raise ValueError("features column count must match feature_names")
    return array


def _as_target_matrix(values: npt.ArrayLike) -> FloatArray:
    array = np.asarray(values, dtype=np.float64)
    if array.ndim == 1:
        array = array.reshape(-1, 1)
    if array.ndim != 2:
        raise ValueError("targets must be a 2D array")
    return array


def _assert_full_prediction_coverage(prediction_counts: IndexArray) -> None:
    """Require every held-out row to be predicted exactly once.

    Predictions are preallocated with uninitialized memory and filled per
    fold, so a fold generator that skips a row (count 0) or covers it in more
    than one held-out fold (count > 1) would silently score garbage or
    overwritten values. Both cases must raise before scoring.
    """
    if np.all(prediction_counts == 1):
        return
    unpredicted = np.flatnonzero(prediction_counts == 0)
    repredicted = np.flatnonzero(prediction_counts > 1)
    raise ValueError(
        "Cross-validation folds must predict every held-out row exactly once; "
        f"rows never predicted: {unpredicted.tolist()}; "
        f"rows predicted more than once: {repredicted.tolist()}"
    )


def _validate_row_counts(
    features: FloatArray,
    targets: FloatArray,
    groups: npt.NDArray[np.str_],
) -> None:
    if features.shape[0] != targets.shape[0]:
        raise ValueError("features and targets must have the same row count")
    if groups.shape[0] != features.shape[0]:
        raise ValueError("groups length must match row count")


def _shuffled_groups(
    unique_groups: npt.NDArray[np.str_],
    random_seed: int,
) -> npt.NDArray[np.str_]:
    rng = np.random.default_rng(random_seed)
    shuffled = unique_groups.copy()
    rng.shuffle(shuffled)
    return shuffled


def _r2_score(y_true: FloatArray, y_pred: FloatArray) -> float:
    residual_sum = float(np.sum((y_true - y_pred) ** 2))
    centered_sum = float(np.sum((y_true - np.mean(y_true)) ** 2))
    if centered_sum == 0.0:
        return float("nan")
    return 1.0 - (residual_sum / centered_sum)


def _mae(y_true: FloatArray, y_pred: FloatArray) -> float:
    return float(np.mean(np.abs(y_true - y_pred)))


def _bootstrap_metric_cis(
    y_true: FloatArray,
    y_pred: FloatArray,
    *,
    bootstrap_iterations: int,
    rng: np.random.Generator,
) -> tuple[tuple[float, float], tuple[float, float]]:
    if bootstrap_iterations < 1:
        r2 = _r2_score(y_true, y_pred)
        mae = _mae(y_true, y_pred)
        return (r2, r2), (mae, mae)
    r2_values: list[float] = []
    mae_values: list[float] = []
    for _ in range(bootstrap_iterations):
        sample_indices = rng.integers(0, y_true.shape[0], size=y_true.shape[0])
        sample_truth = y_true[sample_indices]
        sample_pred = y_pred[sample_indices]
        r2 = _r2_score(sample_truth, sample_pred)
        if isfinite(r2):
            r2_values.append(r2)
        mae_values.append(_mae(sample_truth, sample_pred))
    r2_ci = _percentile_ci(np.asarray(r2_values, dtype=np.float64))
    mae_ci = _percentile_ci(np.asarray(mae_values, dtype=np.float64))
    return r2_ci, mae_ci


def _percentile_ci(values: FloatArray) -> tuple[float, float]:
    if values.size == 0:
        return float("nan"), float("nan")
    low, high = np.percentile(values, [2.5, 97.5])
    return float(low), float(high)
