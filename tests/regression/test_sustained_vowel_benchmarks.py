"""Opt-in pytest wrappers for the sustained-vowel benchmark suite."""

from __future__ import annotations

import json
import os

import pytest

from benchmarks.compare import baseline_dir, compare_to_baseline
from benchmarks.run import run_suite
from benchmarks.suites import latest_blessed_baseline

BASELINE_NAME = latest_blessed_baseline("sustained-vowel")

pytestmark = pytest.mark.regression


def _require_enabled() -> None:
    if os.environ.get("VOCAL_ANALYZER_RUN_REGRESSION") == "1":
        return
    pytest.skip("Set VOCAL_ANALYZER_RUN_REGRESSION=1 to run the local regression suite.")


def _require_baseline() -> None:
    if BASELINE_NAME is None:
        pytest.skip("No blessed sustained-vowel baseline is configured.")
    if baseline_dir(BASELINE_NAME, "sustained-vowel").exists():
        return
    pytest.skip(f"Baseline {BASELINE_NAME!r} has not been generated yet.")


def test_sustained_vowel_suite_matches_blessed_baseline() -> None:
    _require_enabled()
    _require_baseline()

    run_dir = run_suite("sustained-vowel")
    assert BASELINE_NAME is not None
    comparison = compare_to_baseline(
        run_dir,
        BASELINE_NAME,
        suite_name="sustained-vowel",
    )
    assert comparison["passed"], json.dumps(comparison, indent=2)
