"""Opt-in pytest wrappers for the local benchmark suite."""

from __future__ import annotations

import json
import os

import pytest

from benchmarks.compare import baseline_dir, compare_to_baseline, exact_stability_check
from benchmarks.run import run_public_suite
from benchmarks.suites import latest_blessed_baseline

BASELINE_NAME = latest_blessed_baseline("public-seed")

pytestmark = pytest.mark.regression


def _require_enabled() -> None:
    if os.environ.get("VOCAL_ANALYZER_RUN_REGRESSION") == "1":
        return
    pytest.skip("Set VOCAL_ANALYZER_RUN_REGRESSION=1 to run the local regression suite.")


def _require_baseline() -> None:
    if BASELINE_NAME is None:
        pytest.skip("No blessed public-seed baseline is configured.")
    if baseline_dir(BASELINE_NAME).exists():
        return
    pytest.skip(f"Baseline {BASELINE_NAME!r} has not been generated yet.")


def test_public_suite_matches_blessed_baseline() -> None:
    _require_enabled()
    _require_baseline()

    run_dir = run_public_suite()
    assert BASELINE_NAME is not None
    comparison = compare_to_baseline(run_dir, BASELINE_NAME)
    assert comparison["passed"], json.dumps(comparison, indent=2)


def test_public_suite_is_locally_stable() -> None:
    _require_enabled()

    stability = exact_stability_check()
    assert stability["passed"], json.dumps(stability, indent=2)
