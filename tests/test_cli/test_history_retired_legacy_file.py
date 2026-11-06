"""The ``history`` command with a retired ``history.json`` in the data folder."""

from __future__ import annotations

import json

from typer.testing import CliRunner

from tests.helpers.cli_analyze import _seed_session, _widen_console
from vocal_analyzer.cli import history_cmd
from vocal_analyzer.cli.app import app
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.jobs import JobStore

runner = CliRunner()


def test_history_with_a_retired_history_file_matches_no_file(tmp_path, monkeypatch) -> None:
    """A retired history.json changes nothing in the history listing."""
    _widen_console(monkeypatch)
    outputs = []
    for name, legacy_rows in (("retired", ["live1", "gone1"]), ("no-file", None)):
        store = JobStore(root=tmp_path / name)
        _seed_session(
            store,
            label="morning warmup",
            created_at="2026-01-01T12:00:00+00:00",
            id_override="live1",
        )
        store.create(Job.new(id="gone1", input={}))
        assert store.delete("gone1") is True
        if legacy_rows is not None:
            (tmp_path / name / "history.json").write_text(
                json.dumps([{"id": row_id} for row_id in legacy_rows])
            )
            store.sweep_orphan_job_dirs()
            assert (tmp_path / name / "history.json.retired").exists()
        monkeypatch.setattr(history_cmd, "JobStore", lambda store=store: store)
        result = runner.invoke(app, ["history"])
        assert result.exit_code == 0
        outputs.append(result.output)

    assert "morning warmup" in outputs[0]
    assert outputs[0] == outputs[1]
