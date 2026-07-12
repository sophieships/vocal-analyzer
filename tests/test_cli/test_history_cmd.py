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

import pytest
from typer.testing import CliRunner

from tests.test_cli.test_display import _make_result as make_analysis_result
from vocal_analyzer.cli import display as display_module
from vocal_analyzer.cli import history_cmd
from vocal_analyzer.cli.app import app
from vocal_analyzer.engine.audio import (
    AudioLoadError,
    AudioTooShortError,
    UnusableAudioError,
)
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
    """--limit both threads into the query and caps the rows the user sees.

    Three sessions are seeded but only the two newest may render under
    ``--limit 2``: the oldest label must be absent. labels[0] is newest.
    """
    _widen_console(monkeypatch)
    captured: dict = {}
    real_list = JobStore.list

    def spy_list(self, **kwargs):
        captured["limit"] = kwargs.get("limit")
        return real_list(self, **kwargs)

    monkeypatch.setattr(JobStore, "list", spy_list)
    _seeded_store(tmp_path, monkeypatch, labels=["newest", "middle", "oldest"])

    result = runner.invoke(app, ["history", "--limit", "2"])

    assert result.exit_code == 0
    assert captured["limit"] == 2
    output = result.output.replace("\n", " ")
    # The two newest render; the out-of-window oldest does not.
    assert "newest" in output
    assert "middle" in output
    assert "oldest" not in output


# --- corrupt-session resilience (M15) --------------------------------------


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


def test_history_skips_corrupt_session(tmp_path, monkeypatch) -> None:
    """One unparseable session must not crash the whole history listing."""
    _widen_console(monkeypatch)
    store = _seeded_store(tmp_path, monkeypatch)  # empty, patched in
    _seed_session(
        store, label="good take", created_at=datetime(2026, 1, 1, 12, 0, tzinfo=UTC).isoformat()
    )
    bad = _seed_corrupt_session(
        store, label="bad take", created_at=datetime(2026, 1, 1, 13, 0, tzinfo=UTC).isoformat()
    )

    result = runner.invoke(app, ["history"])

    assert result.exit_code == 0, result.output
    assert "good take" in result.output.replace("\n", " ")
    # The bad session is named on stderr and dropped from the table.
    assert bad.id in result.stderr
    assert "skipping unreadable session" in result.stderr


def _truncate_result_blob(store: JobStore, job: Job) -> None:
    """Corrupt a session at the storage layer: truncated result JSON."""
    result_path = store._result_path(store.get(job.id) or job)
    result_path.write_text(result_path.read_text()[:40], encoding="utf-8")


def test_history_skips_storage_level_read_errors(tmp_path, monkeypatch) -> None:
    """A truncated on-disk blob (JobReadError inside store.list) is skipped."""
    _widen_console(monkeypatch)
    store = _seeded_store(tmp_path, monkeypatch)
    _seed_session(
        store, label="good take", created_at=datetime(2026, 1, 1, 12, 0, tzinfo=UTC).isoformat()
    )
    truncated = _seed_session(
        store, label="truncated", created_at=datetime(2026, 1, 1, 13, 0, tzinfo=UTC).isoformat()
    )
    _truncate_result_blob(store, truncated)

    result = runner.invoke(app, ["history"])

    assert result.exit_code == 0, result.output
    output = result.output.replace("\n", " ")
    assert "good take" in output
    assert "truncated" not in output


def test_history_all_corrupt_exits_with_hint(tmp_path, monkeypatch) -> None:
    """When every session is unreadable, history exits cleanly with a hint."""
    _widen_console(monkeypatch)
    store = _seeded_store(tmp_path, monkeypatch)
    _seed_corrupt_session(
        store, label="bad", created_at=datetime(2026, 1, 1, 12, 0, tzinfo=UTC).isoformat()
    )

    result = runner.invoke(app, ["history"])

    assert result.exit_code == 0, result.output
    assert "No readable sessions to show" in result.output


def test_compare_explicit_id_names_unreadable_session(tmp_path, monkeypatch) -> None:
    """An explicitly named corrupt session errors cleanly, not a traceback."""
    store = _seeded_store(tmp_path, monkeypatch)
    good = _seed_session(
        store, label="good", created_at=datetime(2026, 1, 1, 12, 0, tzinfo=UTC).isoformat()
    )
    bad = _seed_corrupt_session(
        store, label="bad", created_at=datetime(2026, 1, 1, 13, 0, tzinfo=UTC).isoformat()
    )

    result = runner.invoke(app, ["compare", good.id, bad.id])

    assert result.exit_code == 1
    assert "unreadable" in result.output


def test_compare_explicit_id_names_truncated_session(tmp_path, monkeypatch) -> None:
    """A storage-level read error on a named session errors cleanly too."""
    store = _seeded_store(tmp_path, monkeypatch)
    good = _seed_session(
        store, label="good", created_at=datetime(2026, 1, 1, 12, 0, tzinfo=UTC).isoformat()
    )
    truncated = _seed_session(
        store, label="truncated", created_at=datetime(2026, 1, 1, 13, 0, tzinfo=UTC).isoformat()
    )
    _truncate_result_blob(store, truncated)

    result = runner.invoke(app, ["compare", good.id, truncated.id])

    assert result.exit_code == 1
    assert "unreadable" in result.output


def test_compare_last_skips_corrupt_session(tmp_path, monkeypatch) -> None:
    """`compare --last` compares the readable sessions around a corrupt one."""
    _widen_console(monkeypatch)
    store = _seeded_store(tmp_path, monkeypatch)
    _seed_session(
        store, label="older", created_at=datetime(2026, 1, 1, 10, 0, tzinfo=UTC).isoformat()
    )
    _seed_corrupt_session(
        store, label="corrupt", created_at=datetime(2026, 1, 1, 11, 0, tzinfo=UTC).isoformat()
    )
    _seed_session(
        store, label="newer", created_at=datetime(2026, 1, 1, 12, 0, tzinfo=UTC).isoformat()
    )

    result = runner.invoke(app, ["compare", "--last", "3"])

    assert result.exit_code == 0, result.output
    assert "skipping unreadable session" in result.stderr
    output = result.output.replace("\n", " ")
    assert "older" in output
    assert "newer" in output


# --- _analysis_from_job helper ---------------------------------------------


def test_analysis_from_job_raises_without_result() -> None:
    """A job missing its analysis result raises a clear ValueError."""
    job = Job.new(input={}, label="no-result").with_updates(
        status="done", phase="done", result=None
    )

    with pytest.raises(ValueError, match="has no analysis result"):
        history_cmd._analysis_from_job(job)


# --- _get_session helper ---------------------------------------------------


def test_get_session_exact_hit(tmp_path, monkeypatch) -> None:
    """An exact id hits store.get() directly without scanning the list."""
    store = _seeded_store(tmp_path, monkeypatch, labels=["exact"])
    seeded = store.list(kind="analyze", status="done", label_set=True, limit=10)[0][0]

    found = history_cmd._get_session(store, seeded.id)

    assert found is not None
    assert found.id == seeded.id


def test_get_session_single_prefix_match(tmp_path, monkeypatch) -> None:
    """A non-exact id that is a unique prefix resolves to the one match."""
    store = JobStore(root=tmp_path / "history")
    _seed_session(store, label="prefixed", filename="take.wav")
    seeded = store.list(kind="analyze", status="done", label_set=True, limit=10)[0][0]

    # A strict prefix (not the full id) should not hit store.get() but should
    # resolve via the single-prefix-match branch.
    prefix = seeded.id[:4]
    assert store.get(prefix) is None  # guard: prefix is not itself a real id

    found = history_cmd._get_session(store, prefix)

    assert found is not None
    assert found.id == seeded.id


def test_get_session_ambiguous_prefix_returns_none(tmp_path, monkeypatch) -> None:
    """An ambiguous prefix resolves to None; a unique one still resolves.

    The positive contrast (``abcd1`` -> one job) proves the None for
    ``abcd`` is specifically due to *ambiguity*, not a dead prefix scan
    that always returns None.
    """
    store = JobStore(root=tmp_path / "history")
    # Two jobs sharing a known id prefix make "abcd" ambiguous.
    _seed_session(store, id_override="abcd1111", label="one")
    _seed_session(store, id_override="abcd2222", label="two")

    assert history_cmd._get_session(store, "abcd") is None
    # A prefix unique to one of the two still resolves to that job.
    unique = history_cmd._get_session(store, "abcd1")
    assert unique is not None
    assert unique.id == "abcd1111"


# --- compare command -------------------------------------------------------


def test_compare_two_explicit_ids_renders(tmp_path, monkeypatch) -> None:
    """Two resolvable ids render a side-by-side comparison of the two results.

    The two sessions carry *different* pitch medians so the test proves the
    command compared A against B (not A against itself): both pitch values
    and their delta must appear. The first argument becomes column A.
    """
    _widen_console(monkeypatch)
    store = JobStore(root=tmp_path / "history")
    job_a = _seed_session(
        store,
        label="baseline take",
        created_at="2026-01-02T12:00:00+00:00",
        result=make_analysis_result(pitch_median=150.0),
    )
    job_b = _seed_session(
        store,
        label="latest take",
        created_at="2026-01-01T12:00:00+00:00",
        result=make_analysis_result(pitch_median=200.0),
    )
    monkeypatch.setattr(history_cmd, "JobStore", lambda: store)

    result = runner.invoke(app, ["compare", job_a.id, job_b.id])

    assert result.exit_code == 0
    output = result.output.replace("\n", " ")
    assert "baseline take" in output
    assert "latest take" in output
    # Both distinct pitch values and the +50 Hz delta surface, proving A vs B.
    assert "150.0 Hz" in output
    assert "200.0 Hz" in output
    assert "+50.0 Hz" in output


def test_compare_first_arg_unresolvable_exits(tmp_path, monkeypatch) -> None:
    """A first arg that is neither a session nor a file exits 1 naming it."""
    store = _seeded_store(tmp_path, monkeypatch, labels=["only"])
    real_id = store.list(kind="analyze", status="done", label_set=True, limit=10)[0][0].id

    result = runner.invoke(app, ["compare", "ffffffff", real_id])

    assert result.exit_code == 1
    output = result.output.replace("\n", " ")
    assert "Not found:" in output
    assert "not a session ID or file path" in output
    assert "ffffffff" in output


def test_compare_second_arg_unresolvable_exits(tmp_path, monkeypatch) -> None:
    """A resolvable first arg but unresolvable second arg exits 1."""
    store = _seeded_store(tmp_path, monkeypatch, labels=["only"])
    real_id = store.list(kind="analyze", status="done", label_set=True, limit=10)[0][0].id

    result = runner.invoke(app, ["compare", real_id, "ffffffff"])

    assert result.exit_code == 1
    output = result.output.replace("\n", " ")
    assert "Not found:" in output
    assert "ffffffff" in output


def test_compare_file_path_argument_analyzes_and_renders(tmp_path, monkeypatch) -> None:
    """An argument that is an existing file (not a session) is analyzed."""
    _widen_console(monkeypatch)
    _seeded_store(tmp_path, monkeypatch)  # empty store: args won't resolve as ids

    # Two real files on disk so the file-path fallback is taken for both.
    file_a = tmp_path / "before.wav"
    file_b = tmp_path / "after.wav"
    file_a.write_bytes(b"RIFF")
    file_b.write_bytes(b"RIFF")

    from vocal_analyzer.engine import analyzer as analyzer_module

    analyzed: list[str] = []

    def fake_analyze_file(path, config=None):
        analyzed.append(str(path))
        return make_analysis_result()

    monkeypatch.setattr(analyzer_module, "analyze_file", fake_analyze_file)

    result = runner.invoke(app, ["compare", str(file_a), str(file_b)])

    assert result.exit_code == 0
    # Both files were analyzed and the raw path strings are used as labels.
    assert analyzed == [str(file_a), str(file_b)]
    output = result.output.replace("\n", " ")
    assert "before.wav" in output
    assert "after.wav" in output


def test_compare_mixed_session_and_file_path(tmp_path, monkeypatch) -> None:
    """One arg resolves as a session, the other as a file path."""
    _widen_console(monkeypatch)
    store = _seeded_store(tmp_path, monkeypatch, labels=["saved session"])
    session_id = store.list(kind="analyze", status="done", label_set=True, limit=10)[0][0].id

    audio = tmp_path / "fresh.wav"
    audio.write_bytes(b"RIFF")

    from vocal_analyzer.engine import analyzer as analyzer_module

    monkeypatch.setattr(
        analyzer_module, "analyze_file", lambda path, config=None: make_analysis_result()
    )

    result = runner.invoke(app, ["compare", session_id, str(audio)])

    assert result.exit_code == 0
    output = result.output.replace("\n", " ")
    assert "saved session" in output  # session label
    assert "fresh.wav" in output  # file-path label


def test_compare_session_without_analysis_result_errors_cleanly(tmp_path, monkeypatch) -> None:
    """A resolved session with no stored analysis result exits 1 cleanly.

    The two-argument path extracts each session's analysis via
    ``_analysis_from_job``, which raises ``ValueError`` when a ``done`` job
    carries no ``analysis`` payload. That must surface as a red one-line
    message + exit 1 — never a raw traceback (which under CliRunner shows up
    as an uncaught ``result.exception`` rather than a printed error line).
    """
    store = JobStore(root=tmp_path / "history")
    # A done job resolvable by exact id but missing its analysis result.
    resultless = Job.new(input={}, label="broken", filename="take.wav").with_updates(
        status="done", phase="done", result=None
    )
    store.create(resultless)
    monkeypatch.setattr(history_cmd, "JobStore", lambda: store)

    # Second arg is irrelevant: the first arg errors before it is reached.
    result = runner.invoke(app, ["compare", resultless.id, resultless.id])

    assert result.exit_code == 1
    assert "has no analysis result" in result.output
    assert "Traceback" not in result.output
    # A clean typer.Exit leaves no uncaught application exception behind.
    assert result.exception is None or isinstance(result.exception, SystemExit)


@pytest.mark.parametrize(
    "error",
    [
        AudioLoadError("Could not load audio file."),
        AudioTooShortError("Recording is too short to analyze."),
        UnusableAudioError("Recording contains no voiced audio and cannot be analyzed."),
    ],
    ids=["load", "too_short", "unusable"],
)
def test_compare_file_path_unusable_audio_errors_cleanly(tmp_path, monkeypatch, error) -> None:
    """A file-path argument that is unusable audio exits 1 with a clean message.

    Every audio-load failure ``analyze_file`` can raise must surface as the
    same red one-line message + exit 1 the ``analyze`` command uses, never a
    raw traceback.
    """
    _seeded_store(tmp_path, monkeypatch)  # empty store: the arg won't resolve as an id

    bad = tmp_path / "unusable.wav"
    bad.write_bytes(b"RIFF")
    other = tmp_path / "ok.wav"
    other.write_bytes(b"RIFF")

    from vocal_analyzer.engine import analyzer as analyzer_module

    def raise_error(path, config=None):
        raise error

    monkeypatch.setattr(analyzer_module, "analyze_file", raise_error)

    result = runner.invoke(app, ["compare", str(bad), str(other)])

    assert result.exit_code == 1
    assert str(error) in result.output
    assert "Traceback" not in result.output
    assert result.exception is None or isinstance(result.exception, SystemExit)


def test_compare_last_n_fallback_renders_oldest_to_newest(tmp_path, monkeypatch) -> None:
    """With no ids, compare uses the last N sessions, oldest vs newest."""
    _widen_console(monkeypatch)
    # labels[0] is newest, labels[-1] is oldest (see _seeded_store ordering).
    _seeded_store(tmp_path, monkeypatch, labels=["newest", "middle", "oldest"])

    result = runner.invoke(app, ["compare", "--last", "3"])

    assert result.exit_code == 0
    output = result.output.replace("\n", " ")
    # Oldest and newest of the window are the two compared.
    assert "newest" in output
    assert "oldest" in output


def test_compare_last_n_window_caps_to_requested_count(tmp_path, monkeypatch) -> None:
    """--last caps the window: sessions outside the last N are not compared.

    Four sessions are seeded but ``--last 2`` must compare only the two
    newest (oldest-vs-newest *within the window*), so the two older labels
    must be absent from the rendered comparison.
    """
    _widen_console(monkeypatch)
    # newest -> oldest, strictly decreasing created_at.
    _seeded_store(
        tmp_path,
        monkeypatch,
        labels=["s_newest", "s_second", "s_third", "s_oldest"],
    )

    result = runner.invoke(app, ["compare", "--last", "2"])

    assert result.exit_code == 0
    output = result.output.replace("\n", " ")
    # Window is the two newest; they are the compared pair.
    assert "s_newest" in output
    assert "s_second" in output
    # Out-of-window sessions must not appear.
    assert "s_third" not in output
    assert "s_oldest" not in output


def test_compare_guard_needs_two_sessions(tmp_path, monkeypatch) -> None:
    """Fewer than two sessions trips the guard and exits 0 with a hint."""
    _seeded_store(tmp_path, monkeypatch, labels=["lonely"])

    result = runner.invoke(app, ["compare"])

    assert result.exit_code == 0
    assert "Need at least 2 readable sessions to compare" in result.output


def test_compare_falls_back_to_created_at_label_when_unlabelled(tmp_path, monkeypatch) -> None:
    """When a compared session has no label, its created-at date is the label."""
    _widen_console(monkeypatch)
    store = JobStore(root=tmp_path / "history")
    # Two labelled sessions are needed for list() (it filters label_set), but
    # we blank the label on the on-disk job so the command's
    # ``session.label or session.created_at[:10]`` fallback is exercised.
    _seed_session(store, label="kept", created_at="2026-02-02T09:00:00+00:00")
    _seed_session(store, label="kept2", created_at="2026-02-01T09:00:00+00:00")
    monkeypatch.setattr(history_cmd, "JobStore", lambda: store)

    # Drop labels on the returned Job objects to hit the date fallback.
    real_list = JobStore.list

    def list_without_labels(self, **kwargs):
        jobs, cursor = real_list(self, **kwargs)
        return [job.with_updates(label=None) for job in jobs], cursor

    monkeypatch.setattr(JobStore, "list", list_without_labels)

    result = runner.invoke(app, ["compare", "--last", "2"])

    assert result.exit_code == 0
    output = result.output.replace("\n", " ")
    assert "2026-02-01" in output
    assert "2026-02-02" in output
