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

__all__ = [
    "FEATURE_NAMES",
    "FEATURE_SCHEMA_VERSION",
    "MODEL_SCHEMA_VERSION",
    "OPTIONAL_PERCEPTION_DEPENDENCIES",
    "FeatureVector",
    "PerceptionDependencyError",
    "PerceptualModel",
    "RidgeModel",
    "export_feature_vector",
    "missing_perception_dependencies",
    "perception_extra_available",
    "require_perception_dependencies",
]
