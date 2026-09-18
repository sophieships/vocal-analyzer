from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

WORKFLOW_PATH = Path(".github/workflows/benchmark-smoke.yml")


def _workflow() -> dict[str, Any]:
    # BaseLoader preserves GitHub's literal ``on`` key instead of applying
    # YAML 1.1's obsolete on/off boolean coercion.
    loaded = yaml.load(WORKFLOW_PATH.read_text(), Loader=yaml.BaseLoader)
    assert isinstance(loaded, dict)
    return loaded


def _steps_by_name() -> dict[str, dict[str, Any]]:
    steps = _workflow()["jobs"]["benchmark-smoke"]["steps"]
    return {step["name"]: step for step in steps}


def test_main_push_owns_the_same_paths_as_pull_requests() -> None:
    triggers = _workflow()["on"]
    assert triggers["push"]["branches"] == ["main"]
    assert triggers["push"]["paths"] == triggers["pull_request"]["paths"]


def test_raw_and_normalized_caches_restore_by_content_prefix() -> None:
    steps = _steps_by_name()
    expectations = {
        "Restore corpus archives": "${{ runner.os }}-${{ env.CORPUS_KEY }}-",
        "Restore normalized corpus": "${{ runner.os }}-${{ env.NORMALIZED_KEY }}-",
    }
    for name, prefix in expectations.items():
        step = steps[name]
        assert step["uses"] == "actions/cache/restore@v4"
        assert step["with"]["key"] == f"{prefix}${{{{ github.run_id }}}}"
        assert step["with"]["restore-keys"].strip() == prefix


def test_job_timeout_covers_the_slowest_observed_cold_download() -> None:
    """20 min cancelled a cold run mid-download; keep the headroom that replaced it."""
    job = _workflow()["jobs"]["benchmark-smoke"]
    assert int(job["timeout-minutes"]) >= 45


def test_corpus_save_excludes_in_flight_partial_downloads() -> None:
    """Partial `.tmp` files make tar exit 1 and drop the whole corpus cache."""
    steps = _steps_by_name()
    save_paths = steps["Save corpus archives"]["with"]["path"].split()
    assert "!benchmarks/.cache/downloads/*.tmp" in save_paths
    for name in ("Record cache file counts", "Measure cache growth"):
        assert "-not -name '*.tmp'" in steps[name]["run"]


def test_partial_progress_is_saved_only_when_each_cache_grows() -> None:
    steps = _steps_by_name()
    expectations = {
        "Save corpus archives": (
            "CORPUS_FILES_AFTER",
            "CORPUS_FILES_BEFORE",
            "${{ runner.os }}-${{ env.CORPUS_KEY }}-${{ github.run_id }}",
        ),
        "Save normalized corpus": (
            "NORMALIZED_FILES_AFTER",
            "NORMALIZED_FILES_BEFORE",
            "${{ runner.os }}-${{ env.NORMALIZED_KEY }}-${{ github.run_id }}",
        ),
    }
    assert steps["Measure cache growth"]["if"] == "always()"
    for name, (after, before, key) in expectations.items():
        step = steps[name]
        assert step["uses"] == "actions/cache/save@v4"
        assert step["if"] == f"always() && env.{after} != env.{before}"
        assert step["with"]["key"] == key
