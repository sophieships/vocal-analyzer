"""Tests for writing the practice-record store: appends, deletes, retries and rewrites."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from vocal_analyzer.cli.migrate_cmd import migrate_storage
from vocal_analyzer.storage import practice_db
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web.practice_record import PracticeRecord
from vocal_analyzer.web.practice_records import (
    PracticeRecordConflictError,
    PracticeRecordDeletedError,
    append_practice_record,
    delete_practice_record,
    deleted_practice_record_ids,
    load_practice_records,
)


def _append_take(path: Path, timestamp: str, record_id: str | None = None) -> PracticeRecord:
    record, _ = append_practice_record(
        duration_seconds=30.0,
        percent_in_target=50.0,
        timestamp=timestamp,
        path=path,
        record_id=record_id,
    )

    return record


def _stored_entries(path: Path) -> list[dict[str, object]]:
    with closing(sqlite3.connect(path)) as conn:
        return [json.loads(entry) for (entry,) in conn.execute("SELECT entry FROM records")]


def test_501_creates_keep_501_records(tmp_path: Path) -> None:
    path = tmp_path / "practice.db"
    for i in range(501):
        _append_take(path, f"2026-06-04T00:{i // 60:02d}:{i % 60:02d}+00:00", record_id=f"r{i}")

    ids = [record.id for record in load_practice_records(path)]
    assert len(ids) == 501
    assert (ids[0], ids[-1]) == ("r500", "r0")


def test_create_after_delete_is_refused_and_the_list_stays_empty(tmp_path: Path) -> None:
    path = tmp_path / "practice.db"
    _append_take(path, "2026-06-04T10:00:00+00:00", record_id="gone")
    assert delete_practice_record("gone", path=path) is True

    with pytest.raises(PracticeRecordDeletedError):
        _append_take(path, "2026-06-04T10:05:00+00:00", record_id="gone")
    assert load_practice_records(path) == []
    assert deleted_practice_record_ids(path) == ["gone"]


def test_former_files_import_once_and_are_never_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixtures = Path("tests/fixtures/storage/practice")
    for name in ("practice_records.json", "practice_deleted_ids.json"):
        shutil.copy(fixtures / name, tmp_path / name)
    path = tmp_path / "practice.db"
    expected_ids = [
        "7e57ab1e-0000-4000-8000-000000000003",
        "7e57ab1e-0000-4000-8000-000000000002",
        "7e57ab1e-0000-4000-8000-000000000001",
    ]
    expected_deleted = [
        "5d1e7ed0-0000-4000-8000-000000000001",
        "5d1e7ed0-0000-4000-8000-000000000002",
    ]

    for _start in range(2):
        monkeypatch.setattr(practice_db, "_imported", set())  # a new process
        assert [record.id for record in load_practice_records(path)] == expected_ids
        assert sorted(deleted_practice_record_ids(path)) == expected_deleted
    [newest, *_] = load_practice_records(path)
    assert (newest.id, newest.median_pitch_hz) == ("7e57ab1e-0000-4000-8000-000000000003", 180.5)
    for name in ("practice_records.json", "practice_deleted_ids.json"):
        assert (tmp_path / name).read_bytes() == (fixtures / name).read_bytes()


def test_an_imported_record_keeps_its_analysis_through_an_index_rebuild(tmp_path: Path) -> None:
    jobs = JobStore(tmp_path)
    jobs.create(Job.new(id="older-analysis", input={}))
    jobs.create(Job.new(id="tagged-analysis", input={"record_id": "other"}))
    (tmp_path / "practice_records.json").write_text(
        '[{"id": "a", "timestamp": "2026-06-01T00:00:00+00:00", "duration_seconds": 1,'
        ' "session_id": "older-analysis"},'
        ' {"id": "b", "timestamp": "2026-06-02T00:00:00+00:00", "duration_seconds": 2,'
        ' "session_id": "tagged-analysis"},'
        ' {"id": "c", "timestamp": "2026-06-03T00:00:00+00:00", "duration_seconds": 3,'
        ' "session_id": "deleted-analysis"}]'
    )

    assert [record.id for record in load_practice_records(tmp_path / "practice.db")] == [
        "c",
        "b",
        "a",
    ]
    summary = migrate_storage(
        history_path=tmp_path / "history.json",
        sessions_root=tmp_path / "sessions",
        jobs_root=tmp_path,
        rebuild_index=True,
    )

    assert (summary.errors, summary.jobs_indexed) == ((), 2)
    assert JobStore(tmp_path).analyses_by_record() == {
        "a": "older-analysis",
        "other": "tagged-analysis",
    }


def test_a_deleted_id_in_the_former_files_is_not_imported_as_a_record(tmp_path: Path) -> None:
    path = tmp_path / "practice.db"
    (tmp_path / "practice_records.json").write_text(
        '[{"id": "a", "timestamp": "2026-06-01T00:00:00+00:00", "duration_seconds": 1},'
        ' {"id": "b", "timestamp": "2026-06-02T00:00:00+00:00", "duration_seconds": 2}]'
    )
    (tmp_path / "practice_deleted_ids.json").write_text('["b"]')

    assert [record.id for record in load_practice_records(path)] == ["a"]
    with pytest.raises(PracticeRecordDeletedError):
        _append_take(path, "2026-06-03T00:00:00+00:00", record_id="b")


def test_duplicate_record_id_append_is_a_noop(tmp_path: Path) -> None:
    """A retried Save (same client-minted record_id) must not duplicate the row.

    The store no-ops on the second append and returns the already-stored record,
    so one row survives — the server-side source of truth for #341 idempotency.
    """
    path = tmp_path / "practice.db"
    first, _ = append_practice_record(
        duration_seconds=30.0,
        percent_in_target=70.0,
        timestamp="2026-06-11T00:00:00+00:00",
        record_id="recap-abc",
        path=path,
    )

    # The retry carries the same id and take with a later stamp — the dedupe
    # keys on the id and keeps the first write verbatim, stamp included.
    second, _ = append_practice_record(
        duration_seconds=30.0,
        percent_in_target=70.0,
        timestamp="2026-06-11T00:05:00+00:00",
        record_id="recap-abc",
        path=path,
    )

    loaded = load_practice_records(path)
    assert len(loaded) == 1
    assert loaded[0].id == "recap-abc"
    # The stored record is the FIRST write, untouched by the retry's stamp.
    assert second == first
    assert loaded[0].timestamp == "2026-06-11T00:00:00+00:00"


def test_duplicate_record_id_with_divergent_payload_is_refused(tmp_path: Path, caplog) -> None:
    """A true retry (same payload) no-ops silently; an id reused by a DIFFERENT
    recap is a second take, and accepting it as a retry would lose that take."""
    import logging

    path = tmp_path / "practice.db"
    append_practice_record(
        duration_seconds=30.0,
        percent_in_target=70.0,
        timestamp="2026-06-11T00:00:00+00:00",
        record_id="recap-abc",
        path=path,
    )

    # Identical payload, different (server-stamped) timestamp: an honest retry.
    with caplog.at_level(logging.WARNING):
        append_practice_record(
            duration_seconds=30.0,
            percent_in_target=70.0,
            timestamp="2026-06-11T00:05:00+00:00",
            record_id="recap-abc",
            path=path,
        )
    assert "different payload" not in caplog.text

    # Same id, genuinely different summary: refused, and the store is unchanged.
    before = _stored_entries(path)
    with pytest.raises(PracticeRecordConflictError, match="recap-abc"):
        append_practice_record(
            duration_seconds=999.0,
            percent_in_target=10.0,
            timestamp="2026-06-11T00:06:00+00:00",
            record_id="recap-abc",
            path=path,
        )
    assert _stored_entries(path) == before
    [loaded] = load_practice_records(path)
    assert loaded.duration_seconds == 30.0
    assert loaded.percent_in_target == 70.0


def test_distinct_record_ids_both_persist(tmp_path: Path) -> None:
    """Dedupe keys on the id only — two genuinely different recaps coexist."""
    path = tmp_path / "practice.db"
    append_practice_record(
        duration_seconds=10.0,
        percent_in_target=50.0,
        timestamp="2026-06-11T00:00:00+00:00",
        record_id="recap-a",
        path=path,
    )
    append_practice_record(
        duration_seconds=20.0,
        percent_in_target=60.0,
        timestamp="2026-06-11T00:01:00+00:00",
        record_id="recap-b",
        path=path,
    )

    assert {r.id for r in load_practice_records(path)} == {"recap-a", "recap-b"}


def test_delete_removes_only_the_named_record(tmp_path: Path) -> None:
    path = tmp_path / "practice.db"
    keep, _ = append_practice_record(
        record_id="3a17e500-0000-4000-8000-000000000003",
        duration_seconds=30.0,
        percent_in_target=50.0,
        timestamp="2026-06-09T10:00:00+00:00",
        path=path,
    )
    gone, _ = append_practice_record(
        record_id="3a17e500-0000-4000-8000-000000000004",
        duration_seconds=40.0,
        percent_in_target=60.0,
        timestamp="2026-06-10T10:00:00+00:00",
        path=path,
    )

    assert delete_practice_record(gone.id, path=path) is True

    remaining = load_practice_records(path)
    assert [r.id for r in remaining] == [keep.id]


def test_delete_unknown_id_reports_false(tmp_path: Path) -> None:
    path = tmp_path / "practice.db"
    append_practice_record(
        record_id="3a17e500-0000-4000-8000-000000000005",
        duration_seconds=30.0,
        percent_in_target=50.0,
        timestamp="2026-06-09T10:00:00+00:00",
        path=path,
    )

    assert delete_practice_record("nope", path=path) is False
    assert len(load_practice_records(path)) == 1


def test_delete_with_no_file_reports_false(tmp_path: Path) -> None:
    assert delete_practice_record("anything", path=tmp_path / "none.db") is False


@pytest.mark.skipif(
    os.name == "nt" or os.geteuid() == 0, reason="needs POSIX permissions enforced"
)
def test_write_on_an_unreadable_file_is_refused_and_leaves_it_intact(tmp_path: Path) -> None:
    path = tmp_path / "practice.db"
    stored = _append_take(path, "2026-06-01T10:00:00+00:00")
    original = path.read_bytes()
    path.chmod(0o000)
    try:
        with pytest.raises(sqlite3.OperationalError):
            _append_take(path, "2026-06-02T10:00:00+00:00")
        with pytest.raises(sqlite3.OperationalError):
            delete_practice_record(stored.id, path=path)
    finally:
        path.chmod(0o644)

    assert path.read_bytes() == original


@pytest.mark.parametrize(("field", "corrupt"), [
    ("context", {"extra": 1}),
    ("context", {"context_version": "take-context-v2", "chant": {"level": 2}}),
    ("context", {"feedback": {"saved_mode": "bogus", "intervals": [], "excluded_frames": 0}}),
    ("segment_scores", [{"segment_id": "a", "extra": 1}]),
    ("segment_scores", [{"segment_id": "a", "percent_within": 40, "median_offset": None,
                         "offset_iqr": None, "scored_seconds": 2, "goal_dwell_s": None,
                         "error_unit": "cents", "eligible": True, "reason": None, "pitch_hz": 1}]),
])
def test_corrupt_optional_field_preserves_record_on_later_writes(tmp_path, caplog, field, corrupt):
    """A detail this build cannot read lists as null and survives later writes untouched."""
    from vocal_analyzer.web.dto.practice import PracticeRecordView

    path = tmp_path / "practice.db"
    if field == "context":
        context = json.loads(Path("tests/fixtures/web/take_context.json").read_text())
        corrupt = {**context, **corrupt}
    row = {"id": "kept", "timestamp": "2026-10-19T10:00:00Z", "duration_seconds": 5,
           "median_offset": "10", "error_unit": "cents", field: corrupt}
    path.with_name("practice_records.json").write_text(json.dumps([row]))
    [record] = load_practice_records(path)
    assert record.id == "kept"
    assert record.median_offset == 10
    assert getattr(record, field) is None
    assert f"Nulling invalid {field}" in caplog.text
    assert PracticeRecordView.from_domain(record, None).duration_seconds == 5
    append_practice_record(path=path, timestamp="later", record_id="new", duration_seconds=2,
                           percent_in_target=None)
    assert delete_practice_record("new", path=path) is True
    [stored] = _stored_entries(path)
    assert stored["id"] == "kept"
    assert stored["median_offset"] == "10"
    assert stored[field] == corrupt
    assert [r.id for r in load_practice_records(path)] == ["kept"]


def test_append_reports_creation_when_retry_timestamp_is_identical(tmp_path):
    path = tmp_path / "practice.db"
    first, created = append_practice_record(
        path=path, timestamp="same", record_id="take", duration_seconds=5, percent_in_target=None,
    )
    assert created is True
    retry, created = append_practice_record(
        path=path, timestamp="same", record_id="take", duration_seconds=5, percent_in_target=None,
    )
    assert created is False
    assert first.duration_seconds == retry.duration_seconds == 5
    assert len(_stored_entries(path)) == 1


@pytest.mark.parametrize("field", ["median_offset", "offset_iqr", "scored_seconds"])
@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_the_native_writer_refuses_a_non_finite_offset_statistic(
    tmp_path: Path, field: str, value: float
) -> None:
    path = tmp_path / "practice.db"

    with pytest.raises(ValueError):
        append_practice_record(
            duration_seconds=8.0,
            percent_in_target=None,
            timestamp="2026-10-25T10:00:00+00:00",
            record_id="nonfinite",
            path=path,
            error_unit="cents",
            **{"median_offset": 0.0, "offset_iqr": 100.0, "scored_seconds": 4.0, field: value},
        )

    assert not path.exists()


def test_the_native_writer_refuses_an_unknown_error_unit(tmp_path: Path) -> None:
    path = tmp_path / "practice.db"

    with pytest.raises(ValueError, match="error_unit must be hz or cents"):
        append_practice_record(
            duration_seconds=8.0,
            percent_in_target=None,
            timestamp="2026-10-25T10:00:00+00:00",
            record_id="semitones",
            path=path,
            error_unit="semitones",  # type: ignore[arg-type]
            median_offset=-120.0,
        )

    assert not path.exists()
