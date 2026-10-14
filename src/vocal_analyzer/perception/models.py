"""Perceptual model protocol and dependency-light ridge baseline."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final, Protocol, cast, runtime_checkable

import numpy as np
import numpy.typing as npt

MODEL_SCHEMA_VERSION: Final = "perception-ridge-model-v1"

FloatArray = npt.NDArray[np.float64]


@runtime_checkable
class PerceptualModel(Protocol):
    """Runtime protocol for acoustic-to-perceptual regression models."""

    feature_names: tuple[str, ...]
    target_names: tuple[str, ...]

    def predict(self, features: npt.ArrayLike) -> FloatArray:
        """Predict target ratings for one or more feature rows."""

    def to_dict(self) -> dict[str, object]:
        """Serialize model state into a JSON-compatible mapping."""


@dataclass(frozen=True)
class RidgeModel:
    """Closed-form ridge regression with training-set mean imputation."""

    feature_names: tuple[str, ...]
    target_names: tuple[str, ...]
    coefficients: FloatArray
    intercepts: FloatArray
    imputation_values: FloatArray
    alpha: float = 1.0
    schema_version: str = MODEL_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != MODEL_SCHEMA_VERSION:
            raise ValueError(f"Unsupported model schema {self.schema_version!r}")
        if self.alpha < 0.0:
            raise ValueError("alpha must be non-negative")
        object.__setattr__(self, "coefficients", _as_2d_float_array(self.coefficients))
        object.__setattr__(self, "intercepts", _as_1d_float_array(self.intercepts))
        object.__setattr__(
            self,
            "imputation_values",
            _as_1d_float_array(self.imputation_values),
        )
        if not self.feature_names:
            raise ValueError("feature_names must not be empty")
        if not self.target_names:
            raise ValueError("target_names must not be empty")
        if self.coefficients.shape != (len(self.target_names), len(self.feature_names)):
            raise ValueError(
                f"coefficients shape must be ({len(self.target_names)}, {len(self.feature_names)})"
            )
        if self.intercepts.shape != (len(self.target_names),):
            raise ValueError("intercepts length must match target_names")
        if self.imputation_values.shape != (len(self.feature_names),):
            raise ValueError("imputation_values length must match feature_names")
        if not np.isfinite(self.coefficients).all():
            raise ValueError("coefficients must be finite")
        if not np.isfinite(self.intercepts).all():
            raise ValueError("intercepts must be finite")
        if not np.isfinite(self.imputation_values).all():
            raise ValueError("imputation_values must be finite")

    @classmethod
    def train(
        cls,
        features: npt.ArrayLike,
        targets: npt.ArrayLike,
        *,
        feature_names: tuple[str, ...],
        target_names: tuple[str, ...],
        alpha: float = 1.0,
    ) -> RidgeModel:
        """Fit a closed-form ridge model.

        The intercept column is not regularized. Missing feature values are
        imputed from training-set feature means; all target values must be
        finite because perceptual labels are the supervised signal.
        """
        if alpha < 0.0:
            raise ValueError("alpha must be non-negative")
        x = _as_feature_matrix(features, len(feature_names))
        y = _as_target_matrix(targets)
        if x.shape[0] != y.shape[0]:
            raise ValueError("features and targets must have the same row count")
        if x.shape[1] != len(feature_names):
            raise ValueError("features column count must match feature_names")
        if y.shape[1] != len(target_names):
            raise ValueError("targets column count must match target_names")
        if not np.isfinite(y).all():
            raise ValueError("targets must be finite")
        imputation_values = _column_nan_means(x, feature_names)
        x_imputed = _impute_nan_features(x, imputation_values)
        x_augmented = np.column_stack(
            [
                np.ones(x_imputed.shape[0], dtype=np.float64),
                x_imputed,
            ]
        )
        regularization = np.eye(x_augmented.shape[1], dtype=np.float64) * alpha
        regularization[0, 0] = 0.0
        beta = np.linalg.solve(
            x_augmented.T @ x_augmented + regularization,
            x_augmented.T @ y,
        )
        intercepts = np.asarray(beta[0, :], dtype=np.float64)
        coefficients = np.asarray(beta[1:, :].T, dtype=np.float64)
        return cls(
            feature_names=feature_names,
            target_names=target_names,
            coefficients=coefficients,
            intercepts=intercepts,
            imputation_values=imputation_values,
            alpha=alpha,
        )

    def predict(self, features: npt.ArrayLike) -> FloatArray:
        """Predict target ratings for one or more feature rows."""
        x = _as_feature_matrix(features, len(self.feature_names))
        if x.shape[1] != len(self.feature_names):
            raise ValueError("features column count must match feature_names")
        x_imputed = _impute_nan_features(x, self.imputation_values)
        _reject_non_finite_features(x_imputed, self.feature_names)
        # Correctly rounded sums, so native and browser (Pyodide) runs give
        # bit-identical ratings; a BLAS matmul's summation order differs by platform.
        return np.array(
            [
                [
                    math.fsum((*(row * weights), intercept))
                    for weights, intercept in zip(self.coefficients, self.intercepts, strict=True)
                ]
                for row in x_imputed
            ],
            dtype=np.float64,
        ).reshape(x_imputed.shape[0], len(self.target_names))

    def to_dict(self) -> dict[str, object]:
        """Serialize model state into a JSON-compatible mapping."""
        return {
            "schema_version": self.schema_version,
            "feature_names": list(self.feature_names),
            "target_names": list(self.target_names),
            "coefficients": self.coefficients.tolist(),
            "intercepts": self.intercepts.tolist(),
            "imputation_values": self.imputation_values.tolist(),
            "alpha": self.alpha,
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> RidgeModel:
        """Deserialize a model produced by :meth:`to_dict`."""
        feature_names = _string_tuple(data.get("feature_names"), "feature_names")
        target_names = _string_tuple(data.get("target_names"), "target_names")
        raw_alpha = data.get("alpha", 1.0)
        if not isinstance(raw_alpha, (int, float)):
            raise ValueError("alpha must be numeric")
        return cls(
            feature_names=feature_names,
            target_names=target_names,
            coefficients=cast(
                FloatArray,
                np.asarray(data.get("coefficients"), dtype=np.float64),
            ),
            intercepts=cast(
                FloatArray,
                np.asarray(data.get("intercepts"), dtype=np.float64),
            ),
            imputation_values=np.asarray(data.get("imputation_values"), dtype=np.float64),
            alpha=float(raw_alpha),
            schema_version=str(data.get("schema_version", MODEL_SCHEMA_VERSION)),
        )


def _as_1d_float_array(values: npt.ArrayLike) -> FloatArray:
    array = np.asarray(values, dtype=np.float64)
    if array.ndim != 1:
        raise ValueError("expected a 1D array")
    return array


def _as_2d_float_array(values: npt.ArrayLike) -> FloatArray:
    array = np.asarray(values, dtype=np.float64)
    if array.ndim == 1:
        array = array.reshape(-1, 1)
    if array.ndim != 2:
        raise ValueError("expected a 2D array")
    return array


def _as_feature_matrix(values: npt.ArrayLike, n_features: int) -> FloatArray:
    array = np.asarray(values, dtype=np.float64)
    if array.ndim == 1:
        if array.shape[0] != n_features:
            raise ValueError("1D features length must match feature_names")
        array = array.reshape(1, -1)
    if array.ndim != 2:
        raise ValueError("features must be a 2D array")
    return array


def _as_target_matrix(values: npt.ArrayLike) -> FloatArray:
    array = np.asarray(values, dtype=np.float64)
    if array.ndim == 1:
        array = array.reshape(-1, 1)
    if array.ndim != 2:
        raise ValueError("targets must be a 2D array")
    return array


def _column_nan_means(
    features: FloatArray,
    feature_names: tuple[str, ...],
) -> FloatArray:
    all_nan_columns = np.isnan(features).all(axis=0)
    if all_nan_columns.any():
        missing_names = [
            feature_names[int(column_index)] for column_index in np.flatnonzero(all_nan_columns)
        ]
        raise ValueError(
            "Cannot impute all-NaN feature columns from training-set means: "
            + ", ".join(missing_names)
        )
    means = np.nanmean(features, axis=0)
    return np.asarray(means, dtype=np.float64)


def _impute_nan_features(features: FloatArray, imputation_values: FloatArray) -> FloatArray:
    if features.shape[1] != imputation_values.shape[0]:
        raise ValueError("imputation_values length must match feature columns")
    return np.where(np.isnan(features), imputation_values, features)


def _reject_non_finite_features(
    features: FloatArray,
    feature_names: tuple[str, ...],
) -> None:
    """Reject post-imputation rows that still hold non-finite values.

    Missing values (NaN) are mean-imputed before this check, so any remaining
    non-finite value (for example ``inf``) cannot be validly imputed and must
    fail loudly rather than silently propagating into predictions.

    This is a backstop for direct/programmatic ``predict`` callers that pass raw
    feature arrays. The standard ``export_feature_vector`` pipeline deliberately
    maps non-finite values to NaN (treated as missing), so they are mean-imputed
    rather than reaching this guard.
    """
    non_finite_columns = (~np.isfinite(features)).any(axis=0)
    if not non_finite_columns.any():
        return
    offending_names = [
        feature_names[int(column_index)] for column_index in np.flatnonzero(non_finite_columns)
    ]
    raise ValueError(
        "Cannot predict from non-finite feature values that cannot be imputed: "
        + ", ".join(offending_names)
    )


def _string_tuple(value: object, field_name: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ValueError(f"{field_name} must be a list")
    result = tuple(str(item) for item in value)
    if not result:
        raise ValueError(f"{field_name} must not be empty")
    return result
