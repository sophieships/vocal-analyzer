"""Perceptual-modeling primitives built on analyzer acoustic results."""

from vocal_analyzer.perception.dependencies import (
    OPTIONAL_PERCEPTION_DEPENDENCIES,
    PerceptionDependencyError,
    missing_perception_dependencies,
    perception_extra_available,
    require_perception_dependencies,
)
from vocal_analyzer.perception.features import (
    FEATURE_NAMES,
    FEATURE_SCHEMA_VERSION,
    FeatureVector,
    export_feature_vector,
)
from vocal_analyzer.perception.models import (
    MODEL_SCHEMA_VERSION,
    PerceptualModel,
    RidgeModel,
)
from vocal_analyzer.perception.validation import (
    VALIDATION_SCHEMA_VERSION,
    CrossValidationReport,
    RegressionScore,
    TargetRegressionMetrics,
    cross_validate_ridge,
    grouped_k_fold_indices,
    grouped_train_test_split,
    held_out_ridge_score,
    score_predictions,
)

__all__ = [
    "FEATURE_NAMES",
    "FEATURE_SCHEMA_VERSION",
    "MODEL_SCHEMA_VERSION",
    "OPTIONAL_PERCEPTION_DEPENDENCIES",
    "VALIDATION_SCHEMA_VERSION",
    "CrossValidationReport",
    "FeatureVector",
    "PerceptionDependencyError",
    "PerceptualModel",
    "RegressionScore",
    "RidgeModel",
    "TargetRegressionMetrics",
    "cross_validate_ridge",
    "export_feature_vector",
    "grouped_k_fold_indices",
    "grouped_train_test_split",
    "held_out_ridge_score",
    "missing_perception_dependencies",
    "perception_extra_available",
    "require_perception_dependencies",
    "score_predictions",
]
