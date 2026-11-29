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

import re
import shutil
from concurrent.futures import Executor, Future
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.helpers.optional_dependencies import skip_or_fail
from tests.helpers.web_api import _run_inline_allow_error
from tests.test_web.practice_flow_harness import run_harness
from tests.test_web.surface_harness import render_all
from vocal_analyzer import pipeline
from vocal_analyzer.config import persist_config_update
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web import analysis_runtime, job_maintenance, uploads
from vocal_analyzer.web.app import create_app

_NODE_REASON = "node is required for the frontend JS tests"
_NODE_MODULE = re.compile(r"test_\w+_(dom|js|static)\.py")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Mark ``frontend`` every node test here that is not ``live_python``: each test in a
    ``*_dom``, ``*_js`` or ``*_static`` module, and each ``requires_node`` test elsewhere."""
    here = Path(__file__).parent
    for item in items:
        if not item.path.is_relative_to(here) or item.get_closest_marker("live_python"):
            continue
        if _NODE_MODULE.fullmatch(item.path.name) or item.get_closest_marker("requires_node"):
            item.add_marker(pytest.mark.frontend)


@pytest.fixture(scope="module")
def flow() -> dict[str, Any]:
    """Run every practice_flow.mjs case once and return {case: observations}."""
    return run_harness("practice_flow.mjs")


def pytest_runtest_setup(item: pytest.Item) -> None:
    if item.get_closest_marker("requires_node") is not None and shutil.which("node") is None:
        skip_or_fail(_NODE_REASON, flag="VOCAL_REQUIRE_GOLDEN")


def setup_analysis_store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> JobStore:
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    store = JobStore(tmp_path / "jobstore")

    monkeypatch.setattr(uploads, "upload_dir", upload_dir)
    # Disable the request-triggered sweep throttle so every route call runs the
    # watchdog deterministically (production floors it at 30s; tests that seed a
    # stale job and hit a route rely on the sweep firing immediately).
    monkeypatch.setattr(job_maintenance, "WATCHDOG_MIN_SWEEP_INTERVAL_SECONDS", 0.0)
    monkeypatch.setattr(job_maintenance, "_last_watchdog_sweep_monotonic", None)
    # Hermetic config + prefs: the analysis/read paths resolve the effective
    # profile via load_config()/load_preferences(), so without these the suite
    # reads the developer's real files — changing a setting in the app
    # broke three upload tests. Tests that need their own path re-monkeypatch.
    monkeypatch.setattr(
        "vocal_analyzer.config.get_config_path",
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
    return store


@pytest.fixture
def analysis_store(tmp_path, monkeypatch) -> JobStore:
    return setup_analysis_store(tmp_path, monkeypatch)


class AnalysisExecutor(Executor):
    """Run or capture analysis submissions within the test app."""

    def __init__(self, run=None):
        self.run = run

    def submit(self, fn, /, *args, **kwargs):
        result = self.run(fn, *args, **kwargs) if self.run is not None else None
        future = Future()
        future.set_result(result)
        return future


def _inline_executor(store: JobStore) -> AnalysisExecutor:
    def _run_inline_strict(fn, *args, **kwargs):
        _run_inline_allow_error(fn, *args, **kwargs)
        job = store.get(args[0])
        if job and job.status == "error":
            message = (job.error or {}).get("message")
            raise AssertionError(f"Inline analysis failed during test: {message}")

    return AnalysisExecutor(_run_inline_strict)


@pytest.fixture
def analysis_executor(analysis_store):
    return _inline_executor(analysis_store)


@contextmanager
def analysis_client(store: JobStore, executor: Executor | None = None):
    if executor is None:
        executor = _inline_executor(store)
    app = create_app(job_store=store, executor=executor)
    middleware = next(
        entry
        for entry in app.user_middleware
        if entry.cls is analysis_runtime.AnalysisResourcesMiddleware
    )
    resources = middleware.kwargs["resources"]
    with resources.bind(), TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def client(analysis_store, analysis_executor):
    with analysis_client(analysis_store, analysis_executor) as test_client:
        yield test_client


@pytest.fixture
def feminine_goal(tmp_path):
    """Choose the feminine reference, for tests that read its target bands."""
    persist_config_update(goal_profile="feminine_reference", path=tmp_path / "config.toml")


@pytest.fixture(scope="session")
def rendered_scenarios() -> dict[str, str]:
    """Every surfaces scenario's serialized DOM, rendered once per session."""
    return render_all()
