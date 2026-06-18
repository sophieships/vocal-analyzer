"""Behavioral tests for the ``history`` and ``compare`` CLI commands.

These commands construct ``JobStore()`` with no arguments, which resolves
to the platform data dir. To isolate from a real user's history, every
test seeds a temporary ``JobStore(root=tmp_path)`` and monkeypatches the
module-level ``JobStore`` symbol so the command picks up the temp store.

The canonical ``AnalysisResult`` is reused from ``test_display`` rather
than rebuilt here — it is the established CLI-test factory and already
round-trips through ``to_dict``/``from_dict``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from tests.test_cli.test_display import _make_result as make_analysis_result
from vocal_analyzer.cli import history_cmd
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.storage.jobs import Job, JobStore


def _seed_session(
    store: JobStore,
    *,
    label: str | None = None,
    filename: str | None = "take.wav",
    created_at: str | None = None,
    result: AnalysisResult | None = None,
) -> Job:
    """Create one ``done`` analyze job carrying a real analysis result.

    Returns the persisted job so tests can reference its id/prefix.
    """
    analysis = result if result is not None else make_analysis_result()
    job = Job.new(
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


def test_seed_session_round_trips_analysis(tmp_path, monkeypatch) -> None:
    """The seeding helper persists a result that loads back as an AnalysisResult."""
    store = _seeded_store(tmp_path, monkeypatch, labels=["only"])
    sessions, _ = store.list(kind="analyze", status="done", label_set=True, limit=10)

    assert len(sessions) == 1
    analysis = history_cmd._analysis_from_job(sessions[0])
    assert isinstance(analysis, AnalysisResult)
    assert analysis.pitch.median == make_analysis_result().pitch.median
