"""Stubs that let a CLI ``analyze`` test reach the post-analysis flow, and the
persisted-session factories the ``history`` and ``compare`` tests share.

The canonical ``AnalysisResult`` is reused from ``test_display`` rather
than rebuilt here — it is the established CLI-test factory and already
round-trips through ``to_dict``/``from_dict``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from tests.test_cli.test_display import _make_result as make_analysis_result
from vocal_analyzer.cli import display as display_module
from vocal_analyzer.cli import history_cmd
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.storage import jobs as jobs_module
from vocal_analyzer.storage.job_rows import Job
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


def _widen_console(monkeypatch, width: int = 200) -> None:
    """Force the shared Rich console wide so table columns aren't ellipsized.

    The module-level console is created at import with an 80-col fallback
    (CliRunner is not a TTY), which squeezes ``expand=True`` tables and
    truncates short cells like the ISO date. Widening it lets tests assert
    on the rendered cell text without coupling to terminal width.
    """
    monkeypatch.setattr(display_module.console, "_width", width, raising=False)


def _seed_session(
    store: JobStore,
    *,
    label: str | None = None,
    filename: str | None = "take.wav",
    created_at: str | None = None,
    result: AnalysisResult | None = None,
    id_override: str | None = None,
) -> Job:
    """Create one ``done`` analyze job carrying a real analysis result.

    Returns the persisted job so tests can reference its id/prefix.
    """
    analysis = result if result is not None else make_analysis_result()
    job = Job.new(
        id=id_override,
        input={},
        audio_path="/tmp/take.wav",
        filename=filename,
        label=label,
    ).with_updates(
        status="done",
        phase="done",
        message="Complete",
        result={"analysis": analysis.to_dict()},
    )
    if created_at is not None:
        job = job.with_updates(created_at=created_at)
    store.create(job)
    return job


def _seeded_store(
    tmp_path,
    monkeypatch,
    *,
    count: int = 0,
    labels: list[str] | None = None,
) -> JobStore:
    """Build a temp store, optionally seed N labelled sessions, and patch it in.

    Sessions are seeded with strictly decreasing ``created_at`` so that the
    store's most-recent-first ordering is deterministic: the first label is
    the newest session, the last label is the oldest.
    """
    store = JobStore(root=tmp_path / "history")
    if labels is None and count:
        labels = [f"session-{i}" for i in range(count)]
    if labels:
        base = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
        for offset, label in enumerate(labels):
            created = (base - timedelta(minutes=offset)).isoformat()
            _seed_session(store, label=label, created_at=created)
    monkeypatch.setattr(history_cmd, "JobStore", lambda: store)
    return store


def _seed_corrupt_session(store: JobStore, *, label: str, created_at: str) -> Job:
    """Persist a ``done`` analyze job whose analysis blob won't parse."""
    job = (
        Job.new(input={}, audio_path="/tmp/bad.wav", filename="bad.wav", label=label)
        .with_updates(
            status="done",
            phase="done",
            message="Complete",
            result={"analysis": {"truncated": True}},
        )
        .with_updates(created_at=created_at)
    )
    store.create(job)
    return job


def _truncate_result_blob(store: JobStore, job: Job) -> None:
    """Corrupt a session at the storage layer: truncated result JSON."""
    result_path = store._result_path(store.get(job.id) or job)
    result_path.write_text(result_path.read_text()[:40], encoding="utf-8")
