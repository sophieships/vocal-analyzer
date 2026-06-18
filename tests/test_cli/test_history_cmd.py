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

from typer.testing import CliRunner

from tests.test_cli.test_display import _make_result as make_analysis_result
from vocal_analyzer.cli import display as display_module
from vocal_analyzer.cli import history_cmd
from vocal_analyzer.cli.app import app
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.storage.jobs import Job, JobStore

runner = CliRunner()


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


# --- history command -------------------------------------------------------


def test_history_empty_state_exits_with_hint(tmp_path, monkeypatch) -> None:
    """With no sessions, history prints the hint and exits 0 (early Exit())."""
    _seeded_store(tmp_path, monkeypatch)  # empty store

    result = runner.invoke(app, ["history"])

    assert result.exit_code == 0
    assert "No sessions yet" in result.output
    assert "vocal-analyzer analyze" in result.output


def test_history_renders_populated_rows(tmp_path, monkeypatch) -> None:
    """A populated store renders a row per session with its label."""
    _widen_console(monkeypatch)
    _seeded_store(tmp_path, monkeypatch, labels=["morning warmup", "evening take"])

    result = runner.invoke(app, ["history"])

    assert result.exit_code == 0
    # Both labels surface in the rendered table.
    output = result.output.replace("\n", " ")
    assert "morning warmup" in output
    assert "evening take" in output
    # The ISO date portion of the seeded created_at is shown.
    assert "2026-01-01" in output


def test_history_respects_limit_option(tmp_path, monkeypatch) -> None:
    """--limit is threaded through to the store query, capping the rows shown."""
    captured: dict = {}
    real_list = JobStore.list

    def spy_list(self, **kwargs):
        captured["limit"] = kwargs.get("limit")
        return real_list(self, **kwargs)

    monkeypatch.setattr(JobStore, "list", spy_list)
    _seeded_store(tmp_path, monkeypatch, labels=["a", "b", "c"])

    result = runner.invoke(app, ["history", "--limit", "2"])

    assert result.exit_code == 0
    assert captured["limit"] == 2
