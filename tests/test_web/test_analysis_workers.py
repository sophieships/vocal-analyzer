"""Coverage for the configurable analysis worker-pool size."""

from __future__ import annotations

import pytest

from vocal_analyzer.web.analysis_runtime import (
    ANALYSIS_WORKERS_ENV_VAR,
    DEFAULT_ANALYSIS_WORKERS,
    _resolve_analysis_workers,
)


def test_defaults_when_unset(monkeypatch):
    monkeypatch.delenv(ANALYSIS_WORKERS_ENV_VAR, raising=False)
    assert _resolve_analysis_workers() == DEFAULT_ANALYSIS_WORKERS


@pytest.mark.parametrize(("raw", "expected"), [("6", 6), ("1", 1), ("+5", 5)])
def test_honours_a_valid_override(monkeypatch, raw, expected):
    monkeypatch.setenv(ANALYSIS_WORKERS_ENV_VAR, raw)
    assert _resolve_analysis_workers() == expected


def test_tolerates_surrounding_whitespace(monkeypatch):
    monkeypatch.setenv(ANALYSIS_WORKERS_ENV_VAR, "  4 ")
    assert _resolve_analysis_workers() == 4


@pytest.mark.parametrize("value", ["", "   "])
def test_blank_values_fall_back_to_default(monkeypatch, value):
    monkeypatch.setenv(ANALYSIS_WORKERS_ENV_VAR, value)
    assert _resolve_analysis_workers() == DEFAULT_ANALYSIS_WORKERS


@pytest.mark.parametrize("value", ["abc", "2.5", "0", "-3"])
def test_invalid_or_non_positive_values_fall_back(monkeypatch, value):
    monkeypatch.setenv(ANALYSIS_WORKERS_ENV_VAR, value)
    assert _resolve_analysis_workers() == DEFAULT_ANALYSIS_WORKERS
