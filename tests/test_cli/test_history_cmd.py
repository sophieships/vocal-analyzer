"""Behavioral tests for the ``history`` CLI command.

The command constructs ``JobStore()`` with no arguments, which resolves
to the platform data dir. To isolate from a real user's history, every
test seeds a temporary ``JobStore(root=tmp_path)`` and monkeypatches the
module-level ``JobStore`` symbol so the command picks up the temp store
(``_seeded_store`` in ``tests/helpers/cli_analyze.py``).
"""

from __future__ import annotations

from datetime import UTC, datetime

from typer.testing import CliRunner

from tests.helpers.cli_analyze import (
    _seed_corrupt_session,
    _seed_session,
    _seeded_store,
    _truncate_result_blob,
    _widen_console,
)
from vocal_analyzer.cli.app import app
from vocal_analyzer.storage.jobs import JobStore

runner = CliRunner()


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
