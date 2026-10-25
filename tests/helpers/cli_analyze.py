"""Stubs that let a CLI ``analyze`` test reach the post-analysis flow."""

from __future__ import annotations

from tests.test_cli.test_display import _make_result as make_analysis_result
from vocal_analyzer.storage import jobs as jobs_module
from vocal_analyzer.storage.jobs import JobStore


def _stub_analyze_ok(monkeypatch, result=None):
    """Stub analyze_file so the command reaches the post-analysis flow.

    Returns the AnalysisResult the stub yields so tests can assert on it.
    """
    analysis = result if result is not None else make_analysis_result()
    monkeypatch.setattr(
        "vocal_analyzer.native_inference.analyze_file",
        lambda _path, config=None: analysis,
    )
    return analysis


def _redirect_store(tmp_path, monkeypatch) -> JobStore:
    """Point the analyze save path's JobStore at a temp root.

    The save block imports JobStore from vocal_analyzer.storage.jobs at call
    time, so the source symbol is what must be patched.
    """
    store = JobStore(root=tmp_path / "history")
    monkeypatch.setattr(jobs_module, "JobStore", lambda: store)
    return store
