"""Opt-in pytest wrapper for the gold-standard benchmark suite."""

from __future__ import annotations

import json
import os

import pytest

from benchmarks.compare import baseline_dir, compare_to_baseline
from benchmarks.reporting import write_json
from benchmarks.run import run_suite
from benchmarks.suites import latest_blessed_baseline
from benchmarks.validation_report import write_validation_report

BASELINE_NAME = latest_blessed_baseline("gold-standard")

pytestmark = pytest.mark.regression


def _require_enabled() -> None:
    if os.environ.get("VOCAL_ANALYZER_RUN_REGRESSION") == "1":
        return
    pytest.skip("Set VOCAL_ANALYZER_RUN_REGRESSION=1 to run the local regression suite.")


def _require_baseline() -> None:
    if BASELINE_NAME is None:
        pytest.skip("No blessed gold-standard baseline is configured.")
    if baseline_dir(BASELINE_NAME, "gold-standard").exists():
        return
    pytest.skip(f"Baseline {BASELINE_NAME!r} has not been generated yet.")


def test_gold_standard_suite_matches_blessed_baseline() -> None:
    _require_enabled()
    _require_baseline()

    run_dir = run_suite("gold-standard")
    assert BASELINE_NAME is not None
    comparison = compare_to_baseline(
        run_dir,
        BASELINE_NAME,
        suite_name="gold-standard",
    )
    write_json(run_dir / "comparison.json", comparison)
    write_validation_report(run_dir)
    assert comparison["passed"], json.dumps(comparison, indent=2)
