"""Which deletes keep a recording out of a later restore (storage/deleted_jobs.py).

The restore that reads the record is covered in tests/test_web/test_backup_restore.py.
"""

from __future__ import annotations

import errno
from pathlib import Path

import pytest

from vocal_analyzer.cli.migrate_cmd import migrate_storage
from vocal_analyzer.storage import deleted_jobs
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web.rerun_completion import replace_rerun_source


def _saved(store: JobStore, job_id: str, **job_input: str) -> None:
    store.create(
        Job.new(id=job_id, label="Take", input=job_input).with_updates(status="done", phase="done")
    )


def _deleted(root: Path) -> list[str]:
    return sorted(job_id for job_id, _at in deleted_jobs.read_rows(root / "jobs.db"))


def test_a_re_analysis_that_replaces_its_source_records_the_source(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    _saved(store, "source")
    _saved(store, "rerun", rerun_of="source")

    replace_rerun_source(store, "rerun")

    assert store.get("source") is None
    assert _deleted(tmp_path) == ["source"]


def test_an_index_rebuild_keeps_the_record(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    _saved(store, "gone")
    _saved(store, "kept")
    assert store.delete("gone", remember=True)
    (tmp_path / "history.json").write_text("[]")

    summary = migrate_storage(
        history_path=tmp_path / "history.json",
        sessions_root=tmp_path / "sessions",
        jobs_root=tmp_path,
        rebuild_index=True,
    )

    assert summary.errors == ()
    assert summary.jobs_indexed == 1
    assert _deleted(tmp_path) == ["gone"]


def test_a_rebuild_that_cannot_copy_the_old_record_puts_the_database_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = JobStore(tmp_path)
    _saved(store, "kept")
    (tmp_path / "history.json").write_text("[]")

    def no_space(files: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(deleted_jobs, "read_moved_rows", no_space)

    with pytest.raises(OSError, check=lambda error: error.errno == errno.ENOSPC):
        migrate_storage(
            history_path=tmp_path / "history.json",
            sessions_root=tmp_path / "sessions",
            jobs_root=tmp_path,
            rebuild_index=True,
        )

    assert JobStore(tmp_path).get("kept") is not None
