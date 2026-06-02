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
from vocal_analyzer.perception.reliability import (
    RELIABILITY_SCHEMA_VERSION,
    ReliabilityScore,
    score_reliability,
)
from vocal_analyzer.perception.validation import (
    RATER_GROUP_CIS,
    RATER_GROUP_TRANS_NONBINARY,
    RATER_GROUP_UNSPECIFIED,
    VALIDATION_SCHEMA_VERSION,
    CrossValidationReport,
    RaterGroupRegressionScore,
    RaterGroupValidationReport,
    RegressionScore,
    SkippedRaterGroup,
    TargetRegressionMetrics,
    cross_validate_ridge,
    cross_validate_ridge_by_rater_group,
    grouped_k_fold_indices,
    grouped_train_test_split,
    held_out_ridge_score,
    normalize_rater_group,
    score_predictions,
)

__all__ = [
    "FEATURE_NAMES",
    "FEATURE_SCHEMA_VERSION",
    "MODEL_SCHEMA_VERSION",
    "OPTIONAL_PERCEPTION_DEPENDENCIES",
    "RATER_GROUP_CIS",
    "RATER_GROUP_TRANS_NONBINARY",
    "RATER_GROUP_UNSPECIFIED",
    "RELIABILITY_SCHEMA_VERSION",
    "VALIDATION_SCHEMA_VERSION",
    "CrossValidationReport",
    "FeatureVector",
    "PerceptionDependencyError",
    "PerceptualModel",
    "RaterGroupRegressionScore",
    "RaterGroupValidationReport",
    "RegressionScore",
    "ReliabilityScore",
    "RidgeModel",
    "SkippedRaterGroup",
    "TargetRegressionMetrics",
    "cross_validate_ridge",
    "cross_validate_ridge_by_rater_group",
    "export_feature_vector",
    "grouped_k_fold_indices",
    "grouped_train_test_split",
    "held_out_ridge_score",
    "missing_perception_dependencies",
    "normalize_rater_group",
    "perception_extra_available",
    "require_perception_dependencies",
    "score_predictions",
    "score_reliability",
]
