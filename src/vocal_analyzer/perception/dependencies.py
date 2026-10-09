"""Optional dependency guards for perceptual validation workflows."""

from __future__ import annotations

from importlib.util import find_spec
from typing import Final

OPTIONAL_PERCEPTION_DEPENDENCIES: Final[tuple[str, ...]] = (
    "openpyxl",
    "sklearn",
    "statsmodels",
)

# Import module names whose install/distribution package name differs. Modules
# absent from this mapping install under their own name.
_INSTALL_PACKAGE_NAMES: Final[dict[str, str]] = {
    "sklearn": "scikit-learn",
}


def _install_package_name(module_name: str) -> str:
    """Return the install/distribution package name for an import module."""
    return _INSTALL_PACKAGE_NAMES.get(module_name, module_name)


class PerceptionDependencyError(ImportError):
    """Raised when a workflow needs the optional perception extra."""


def missing_perception_dependencies() -> tuple[str, ...]:
    """Return optional perception dependencies that are not importable."""
    missing: list[str] = []
    for module_name in OPTIONAL_PERCEPTION_DEPENDENCIES:
        if find_spec(module_name) is None:
            missing.append(module_name)
    return tuple(missing)


def perception_extra_available() -> bool:
    """Return whether the optional ``perception`` extra appears installed."""
    return not missing_perception_dependencies()


def require_perception_dependencies() -> None:
    """Raise a helpful error when the optional perception extra is unavailable."""
    missing = missing_perception_dependencies()
    if not missing:
        return
    missing_list = ", ".join(_install_package_name(module) for module in missing)
    raise PerceptionDependencyError(
        "The optional perception dependencies are required for this workflow. "
        f"Missing: {missing_list}. Install with `uv sync --inexact --extra perception`."
    )
