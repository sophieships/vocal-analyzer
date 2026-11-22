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


def _stored(**changes: object) -> dict[str, object]:
    stored = {
        "schema_version": _fitted_ridge_model().schema_version,
        "feature_names": ["a", "b"],
        "target_names": ["y"],
        "coefficients": [[0.5, 0.25]],
        "intercepts": [1.0],
        "imputation_values": [0.0, 0.0],
        "alpha": 1.0,
    }
    return {**stored, **changes}


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"schema_version": "ridge-v0"}, "Unsupported model schema 'ridge-v0'"),
        ({"alpha": -1.0}, "alpha must be non-negative"),
        ({"alpha": "1"}, "alpha must be numeric"),
        ({"feature_names": "a,b"}, "feature_names must be a list"),
        ({"target_names": []}, "target_names must not be empty"),
        ({"coefficients": [[[0.5, 0.25]]]}, "expected a 2D array"),
        ({"intercepts": [[1.0]]}, "expected a 1D array"),
        ({"coefficients": [[0.5]]}, "coefficients shape must be (1, 2)"),
        ({"intercepts": [1.0, 2.0]}, "intercepts length must match target_names"),
        ({"imputation_values": [0.0]}, "imputation_values length must match feature_names"),
        ({"coefficients": [[0.5, float("inf")]]}, "coefficients must be finite"),
        ({"intercepts": [float("nan")]}, "intercepts must be finite"),
        ({"imputation_values": [0.0, float("nan")]}, "imputation_values must be finite"),
    ],
)
def test_a_stored_model_that_cannot_predict_is_refused(changes: dict, message: str) -> None:
    with pytest.raises(ValueError) as refused:
        RidgeModel.from_dict(_stored(**changes))

    assert str(refused.value) == message


@pytest.mark.parametrize(
    ("features", "targets", "message"),
    [
        (np.ones((3, 2)), np.ones(2), "features and targets must have the same row count"),
        (np.ones((2, 3)), np.ones(2), "features column count must match feature_names"),
        (np.ones((2, 2)), np.ones((2, 2)), "targets column count must match target_names"),
        (np.ones((2, 2, 1)), np.ones(2), "features must be a 2D array"),
        (np.ones(3), np.ones(1), "1D features length must match feature_names"),
        (np.ones((2, 2)), np.ones((2, 1, 1)), "targets must be a 2D array"),
    ],
)
def test_training_refuses_mismatched_features_and_targets(features, targets, message) -> None:
    with pytest.raises(ValueError) as refused:
        RidgeModel.train(features, targets, feature_names=("a", "b"), target_names=("y",))

    assert str(refused.value) == message


def test_training_refuses_a_negative_alpha_and_prediction_a_wrong_width() -> None:
    with pytest.raises(ValueError, match="alpha must be non-negative"):
        RidgeModel.train(
            np.ones((2, 2)), np.ones(2), feature_names=("a", "b"), target_names=("y",), alpha=-0.5
        )
    with pytest.raises(ValueError, match="features column count must match feature_names"):
        RidgeModel.from_dict(_stored()).predict(np.ones((1, 3)))
    assert RidgeModel.from_dict(_stored()).predict([[2.0, 4.0]]).tolist() == [[3.0]]
