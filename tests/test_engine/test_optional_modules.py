"""Tests for the optional-module probe shared by doctor, config and transcription."""

from __future__ import annotations

import importlib.util

from vocal_analyzer.engine.optional_modules import module_installed


def test_module_installed_finds_a_stdlib_module() -> None:
    assert module_installed("json") is True


def test_module_installed_reports_an_absent_module_as_missing() -> None:
    assert module_installed("no_such_module_xyz") is False


def test_module_installed_reports_a_parent_that_fails_to_import_as_missing(monkeypatch) -> None:
    def broken_find_spec(name, *args, **kwargs):
        raise ImportError(f"parent of {name} failed to import")

    monkeypatch.setattr(importlib.util, "find_spec", broken_find_spec)

    assert module_installed("json") is False
