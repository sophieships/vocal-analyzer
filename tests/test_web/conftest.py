"""Shared fail-loud node guard for the frontend JS tests.

Most tests in this package shell out to a ``node`` runtime to exercise the
vanilla-JS logic modules. Locally they should skip cleanly when a contributor
has no node installed; in CI a missing node must fail loudly instead of
silently vanishing (a broken node setup would otherwise leave most
frontend-logic coverage green-but-absent).

Mark such a test with ``@pytest.mark.requires_node``. The hook below turns the
marker into a skip locally and an error when ``VOCAL_REQUIRE_GOLDEN=1`` (which
the CI workflow always sets). This mirrors the node-presence half of the
inline ``_require_runtime`` guards the jsdom DOM-golden tests keep (those
also check for their jsdom node_modules), centralized so every
``requires_node``-marked test gets the same fail-loud behavior.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.test_web.home_practice_harness import render_all
from vocal_analyzer import pipeline
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web import analysis_runtime, uploads
from vocal_analyzer.web.app import create_app

_NODE_REASON = "node is required for the frontend JS tests"

# The practice_flow.mjs jsdom harness, shared by the Practice flow test modules.
REPO_ROOT = Path(__file__).resolve().parents[2]
HARNESS_DIR = REPO_ROOT / "tests" / "web_golden"
HARNESS_ENTRYPOINT = HARNESS_DIR / "practice_flow.mjs"
HARNESS_NODE_MODULES = HARNESS_DIR / "node_modules"


def _require_runtime() -> None:
    """Require node + jsdom; skip locally, fail under VOCAL_REQUIRE_GOLDEN=1."""
    if shutil.which("node") is not None and HARNESS_NODE_MODULES.exists():
        return
    message = "node and tests/web_golden/node_modules (make web-golden-install) are required"
    if os.environ.get("VOCAL_REQUIRE_GOLDEN") == "1":
        raise AssertionError(f"VOCAL_REQUIRE_GOLDEN=1 but {message}")
    pytest.skip(message)


@pytest.fixture(scope="module")
def flow() -> dict[str, Any]:
    """Run every harness case once and return {case: observations}."""
    _require_runtime()
    proc = subprocess.run(
        ["node", str(HARNESS_ENTRYPOINT)],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        timeout=180,
        check=False,
    )
    if proc.returncode != 0 or proc.stderr.strip():
        raise AssertionError(
            f"practice_flow harness failed (rc={proc.returncode}).\n"
            f"--- stdout ---\n{proc.stdout[:2000]}\n--- stderr ---\n{proc.stderr}"
        )
    return json.loads(proc.stdout)


def pytest_runtest_setup(item: pytest.Item) -> None:
    if item.get_closest_marker("requires_node") is None:
        return
    if shutil.which("node") is not None:
        return
    if os.environ.get("VOCAL_REQUIRE_GOLDEN") == "1":
        pytest.fail(
            f"VOCAL_REQUIRE_GOLDEN=1 but {_NODE_REASON}. "
            "CI must install node before invoking pytest — a silent skip here "
            "would drop the frontend-logic coverage while CI stayed green.",
            pytrace=False,
        )
    pytest.skip(_NODE_REASON)


@pytest.fixture
def client(tmp_path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    store = JobStore(tmp_path / "jobstore")

    monkeypatch.setattr(uploads, "upload_dir", upload_dir)
    monkeypatch.setattr(analysis_runtime, "_job_store", store)
    # Disable the request-triggered sweep throttle so every route call runs the
    # watchdog deterministically (production floors it at 30s; tests that seed a
    # stale job and hit a route rely on the sweep firing immediately).
    monkeypatch.setattr(analysis_runtime, "WATCHDOG_MIN_SWEEP_INTERVAL_SECONDS", 0.0)
    monkeypatch.setattr(analysis_runtime, "_last_watchdog_sweep_monotonic", None)
    # Hermetic config + prefs: the analysis/read paths resolve the effective
    # profile via load_config()/load_preferences(), so without these the suite
    # reads the developer's real files — toggling gender coding in the app
    # broke three upload tests. Tests that need their own path re-monkeypatch.
    monkeypatch.setattr(
        "vocal_analyzer.cli.config.get_config_path",
        lambda: tmp_path / "config.toml",
    )
    monkeypatch.setattr(
        "vocal_analyzer.web.preferences.get_preferences_path",
        lambda: tmp_path / "preferences.json",
    )
    workspace = SimpleNamespace(
        sound=object(),
        audio_info=SimpleNamespace(sample_rate=44_100),
        selected_formant_ceiling_hz=5250.0,
        formant_analysis=SimpleNamespace(formant=object()),
    )
    monkeypatch.setattr(
        pipeline,
        "prepare_analysis_workspace",
        lambda *_args, **_kwargs: workspace,
    )
    monkeypatch.setattr(
        analysis_runtime,
        "try_compute_speaker_embedding",
        lambda *_args, **_kwargs: (None, "model_not_downloaded"),
    )

    def _run_inline_strict(fn, *args, **kwargs):
        fn(*args, **kwargs)
        job_id = args[0] if args else None
        if job_id is not None:
            job = analysis_runtime._get_job_store().get(job_id)
            if job and job.status == "error":
                message = (job.error or {}).get("message")
                raise AssertionError(f"Inline analysis failed during test: {message}")
        return SimpleNamespace(result=lambda: None)

    monkeypatch.setattr(analysis_runtime._executor, "submit", _run_inline_strict)

    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def rendered_scenarios() -> dict[str, str]:
    """Every home_practice scenario's serialized DOM, rendered once per session."""
    return render_all()
