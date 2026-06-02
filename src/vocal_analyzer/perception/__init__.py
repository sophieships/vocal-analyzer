"""Perceptual-modeling primitives built on analyzer acoustic results."""

from vocal_analyzer.perception.dependencies import (
    OPTIONAL_PERCEPTION_DEPENDENCIES,
    PerceptionDependencyError,
    missing_perception_dependencies,
    perception_extra_available,
    require_perception_dependencies,
)

__all__ = [
    "OPTIONAL_PERCEPTION_DEPENDENCIES",
    "PerceptionDependencyError",
    "missing_perception_dependencies",
    "perception_extra_available",
    "require_perception_dependencies",
]
