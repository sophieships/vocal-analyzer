"""Tests for optional perception dependency guards."""

from __future__ import annotations

import importlib.machinery

import pytest

import vocal_analyzer.perception.dependencies as dependencies
from vocal_analyzer.perception import (
    PerceptionDependencyError,
    missing_perception_dependencies,
    perception_extra_available,
    require_perception_dependencies,
)


def test_importing_perception_core_does_not_require_optional_extra() -> None:
    # The functions are importable in the core environment; workflows that need
    # the optional scientific stack call require_perception_dependencies().
    assert callable(missing_perception_dependencies)
    assert isinstance(perception_extra_available(), bool)


def test_require_perception_dependencies_reports_missing_extra(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_find_spec(module_name: str) -> importlib.machinery.ModuleSpec | None:
        if module_name == "sklearn":
            return None
        return importlib.machinery.ModuleSpec(module_name, loader=None)

    monkeypatch.setattr(dependencies, "find_spec", fake_find_spec)

    assert missing_perception_dependencies() == ("sklearn",)
    with pytest.raises(PerceptionDependencyError, match="uv sync --extra perception"):
        require_perception_dependencies()


def test_dependency_error_reports_install_package_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_find_spec(module_name: str) -> importlib.machinery.ModuleSpec | None:
        if module_name == "sklearn":
            return None
        return importlib.machinery.ModuleSpec(module_name, loader=None)

    monkeypatch.setattr(dependencies, "find_spec", fake_find_spec)

    with pytest.raises(PerceptionDependencyError) as exc_info:
        require_perception_dependencies()

    message = str(exc_info.value)
    # The import module name differs from the install/distribution name; the
    # user-facing error must name the package they can actually install.
    assert "scikit-learn" in message
    assert "sklearn" not in message
    assert "uv sync --extra perception" in message
