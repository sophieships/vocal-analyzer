"""Tests for dependency-light perceptual models."""

from __future__ import annotations

import numpy as np
import pytest

from vocal_analyzer.perception.models import PerceptualModel, RidgeModel

FEATURE_NAMES = ("x0", "x1")
TARGET_NAMES = ("severity",)


def test_ridge_model_recovers_known_synthetic_regression() -> None:
    features = np.asarray(
        [
            [0.0, 0.0],
            [1.0, 0.0],
            [0.0, 2.0],
            [2.0, 1.0],
            [3.0, 4.0],
        ]
    )
    targets = 1.0 + 2.0 * features[:, 0] - 0.5 * features[:, 1]

    model = RidgeModel.train(
        features,
        targets,
        feature_names=FEATURE_NAMES,
        target_names=TARGET_NAMES,
        alpha=0.0,
    )

    assert isinstance(model, PerceptualModel)
    np.testing.assert_allclose(model.intercepts, [1.0], atol=1e-10)
    np.testing.assert_allclose(model.coefficients, [[2.0, -0.5]], atol=1e-10)
    np.testing.assert_allclose(
        model.predict(np.asarray([4.0, 6.0])),
        [[6.0]],
        atol=1e-10,
    )


def test_ridge_model_imputes_missing_features_from_training_means() -> None:
    features = np.asarray(
        [
            [0.0, 1.0],
            [2.0, np.nan],
            [4.0, 5.0],
            [6.0, 7.0],
        ]
    )
    targets = np.asarray([1.0, 2.0, 3.0, 4.0])

    model = RidgeModel.train(
        features,
        targets,
        feature_names=FEATURE_NAMES,
        target_names=TARGET_NAMES,
        alpha=0.1,
    )

    np.testing.assert_allclose(model.imputation_values, [3.0, 13.0 / 3.0])
    prediction = model.predict(np.asarray([np.nan, 3.0]))
    assert prediction.shape == (1, 1)
    assert np.isfinite(prediction).all()


def test_ridge_model_round_trip_preserves_predictions() -> None:
    features = np.asarray(
        [
            [0.0, 0.0],
            [1.0, 0.0],
            [0.0, 1.0],
            [1.0, 1.0],
        ]
    )
    targets = np.column_stack(
        [
            1.0 + features[:, 0],
            -2.0 + features[:, 1],
        ]
    )
    model = RidgeModel.train(
        features,
        targets,
        feature_names=FEATURE_NAMES,
        target_names=("roughness", "breathiness"),
        alpha=0.2,
    )

    restored = RidgeModel.from_dict(model.to_dict())

    assert restored.feature_names == model.feature_names
    assert restored.target_names == model.target_names
    np.testing.assert_allclose(
        restored.predict(features),
        model.predict(features),
    )


def test_ridge_model_rejects_nonfinite_targets() -> None:
    with pytest.raises(ValueError, match="targets must be finite"):
        RidgeModel.train(
            [[1.0, 2.0]],
            [np.nan],
            feature_names=FEATURE_NAMES,
            target_names=TARGET_NAMES,
        )


def test_ridge_model_rejects_all_nan_feature_column() -> None:
    with pytest.raises(ValueError, match=r"all-NaN feature columns.*x1"):
        RidgeModel.train(
            [[1.0, np.nan], [2.0, np.nan], [3.0, np.nan]],
            [1.0, 2.0, 3.0],
            feature_names=FEATURE_NAMES,
            target_names=TARGET_NAMES,
        )


def _fitted_ridge_model() -> RidgeModel:
    features = np.asarray(
        [
            [0.0, 1.0],
            [2.0, 3.0],
            [4.0, 5.0],
            [6.0, 7.0],
        ]
    )
    targets = np.asarray([1.0, 2.0, 3.0, 4.0])
    return RidgeModel.train(
        features,
        targets,
        feature_names=FEATURE_NAMES,
        target_names=TARGET_NAMES,
        alpha=0.1,
    )


def test_ridge_model_predict_rejects_inf_feature_values() -> None:
    model = _fitted_ridge_model()

    with pytest.raises(ValueError, match=r"non-finite.*x0"):
        model.predict(np.asarray([np.inf, 4.0]))


def test_ridge_model_predict_rejects_all_invalid_feature_row() -> None:
    model = _fitted_ridge_model()

    with pytest.raises(ValueError, match=r"non-finite.*x0.*x1"):
        model.predict(np.asarray([np.inf, -np.inf]))


def test_ridge_model_predict_rejects_inf_in_one_row_of_a_batch() -> None:
    model = _fitted_ridge_model()
    # A multi-row batch where only the second row holds a non-finite value: the
    # column-wise guard must still reject the whole batch and name the feature.
    batch = np.asarray([[1.0, 2.0], [np.inf, 3.0]])

    with pytest.raises(ValueError, match=r"non-finite.*x0"):
        model.predict(batch)


def test_ridge_model_predict_sums_without_rounding_loss() -> None:
    # 1e16 + 1 rounds back to 1e16 in float64, so left-to-right summation gives 0
    # where the exact sum is 1; native and browser builds must agree on the exact sum.
    model = RidgeModel(
        feature_names=("a", "b", "c"),
        target_names=("y", "z"),
        coefficients=np.asarray([[1.0, 1.0, 1.0], [2.0, 0.0, 2.0]]),
        intercepts=np.asarray([0.5, 3.0]),
        imputation_values=np.asarray([0.0, 0.0, 0.0]),
    )

    prediction = model.predict(np.asarray([[1e16, 1.0, -1e16], [1.0, 2.0, 3.0]]))

    assert prediction.tolist() == [[1.5, 3.0], [6.5, 11.0]]
