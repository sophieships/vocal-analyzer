"""Tests for writing the practice-record store: appends, deletes, retries and rewrites."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from vocal_analyzer.web.practice_record import PracticeRecord
from vocal_analyzer.web.practice_records import (
    MAX_RECORDS,
    PracticeRecordConflictError,
    append_practice_record,
    delete_practice_record,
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


def test_append_replace_failure_keeps_prior_records_and_cleans_temp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "practice.json"
    first, _ = append_practice_record(
        duration_seconds=10.0,
        percent_in_target=50.0,
        timestamp="2026-06-04T10:00:00+00:00",
        path=path,
    )

    def fail_replace(_source: object, _target: object) -> None:
        raise OSError("simulated replace failure")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(OSError, match="simulated replace failure"):
        append_practice_record(
            duration_seconds=20.0,
            percent_in_target=75.0,
            timestamp="2026-06-04T11:00:00+00:00",
            path=path,
        )

    assert [record.id for record in load_practice_records(path)] == [first.id]
    assert not path.with_name(path.name + ".tmp").exists()


def test_delete_tombstone_precedes_record_removal(tmp_path, monkeypatch) -> None:
    from vocal_analyzer.storage.atomic import atomic_write_text as real_atomic_write_text
    from vocal_analyzer.web import practice_records

    tombstones_at_removal = []

    def tracking_write(path: Path, body: str, *, encoding: str = "utf-8") -> None:
        if path.name == "practice.json" and json.loads(body) == []:
            tombstones_at_removal.append(
                json.loads((tmp_path / "practice_deleted_ids.json").read_text())
            )
        real_atomic_write_text(path, body, encoding=encoding)

    monkeypatch.setattr(practice_records, "atomic_write_text", tracking_write)
    path = tmp_path / "practice.json"
    append_practice_record(
        duration_seconds=10,
        percent_in_target=50,
        record_id="deleted",
        timestamp="2026-06-04T10:00:00+00:00",
        path=path,
    )
    assert delete_practice_record("deleted", path=path) is True
    assert tombstones_at_removal == [["deleted"]]
    assert load_practice_records(path) == []


def test_records_capped_at_max(tmp_path: Path, caplog) -> None:
    path = tmp_path / "practice.json"

    # Strictly increasing, non-wrapping timestamps so eviction order is exact:
    # i -> 00:MM:SS is unique and monotonic for i < 3600.
    def stamp(i: int) -> str:
        return f"2026-06-04T00:{i // 60:02d}:{i % 60:02d}+00:00"

    # Seed a full store in one write (newest first, as appends leave it); only
    # the five appends that cross the cap need to go through the locked path.
    seeded = [
        PracticeRecord(id=f"r{i}", timestamp=stamp(i), duration_seconds=1, percent_in_target=1)
        for i in reversed(range(MAX_RECORDS))
    ]
    path.write_text(json.dumps([record.to_dict() for record in seeded]), encoding="utf-8")
    assert len(load_practice_records(path)) == 500

    for i in range(MAX_RECORDS, MAX_RECORDS + 5):
        append_practice_record(
            duration_seconds=1,
            percent_in_target=1,
            timestamp=stamp(i),
            record_id=f"r{i}",
            path=path,
        )
    ids = [r.id for r in load_practice_records(path)]
    assert len(ids) == 500
    # The cap drops the OLDEST (lowest timestamp), keeping the newest 500.
    assert ids[0] == "r504"  # newest survivor, listed first
    assert ids[-1] == "r5"  # first survivor after the 5 oldest are evicted
    assert not {"r0", "r1", "r2", "r3", "r4"} & set(ids)  # the 5 oldest are gone
    assert load_practice_records(path)[0].retention_dropped_count == 1
    assert caplog.text.count("drops 1 oldest records") == 5


def test_duplicate_record_id_append_is_a_noop(tmp_path: Path) -> None:
    """A retried Save (same client-minted record_id) must not duplicate the row.

    The store no-ops on the second append and returns the already-stored record,
    so one row survives — the server-side source of truth for #341 idempotency.
    """
    path = tmp_path / "practice.json"
    first, _ = append_practice_record(
        duration_seconds=30.0,
        percent_in_target=70.0,
        session_id="sess-1",
        timestamp="2026-06-11T00:00:00+00:00",
        record_id="recap-abc",
        path=path,
    )

    # The retry carries the same id and take with a later stamp — the dedupe
    # keys on the id and keeps the first write verbatim, stamp included.
    second, _ = append_practice_record(
        duration_seconds=30.0,
        percent_in_target=70.0,
        session_id="sess-1",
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


def test_duplicate_record_id_keeps_first_session_link(tmp_path: Path) -> None:
    """A retry whose held take expired between attempts posts session_id=None.
    The dedupe must keep the FIRST (linked) write, never blank its session_id —
    losing the analysis link is exactly the regression #341 guards against."""
    path = tmp_path / "practice.json"
    append_practice_record(
        duration_seconds=30.0,
        percent_in_target=70.0,
        session_id="sess-1",
        timestamp="2026-06-11T00:00:00+00:00",
        record_id="recap-abc",
        path=path,
    )

    kept, _ = append_practice_record(
        duration_seconds=30.0,
        percent_in_target=70.0,
        session_id=None,
        timestamp="2026-06-11T00:05:00+00:00",
        record_id="recap-abc",
        path=path,
    )

    assert kept.session_id == "sess-1"
    [loaded] = load_practice_records(path)
    assert loaded.session_id == "sess-1"


def test_duplicate_record_id_with_divergent_payload_is_refused(tmp_path: Path, caplog) -> None:
    """A true retry (same payload) no-ops silently; an id reused by a DIFFERENT
    recap is a second take, and accepting it as a retry would lose that take."""
    import logging

    path = tmp_path / "practice.json"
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

    # Same id, genuinely different summary: refused, and the file is unchanged.
    before = path.read_text()
    with pytest.raises(PracticeRecordConflictError, match="recap-abc"):
        append_practice_record(
            duration_seconds=999.0,
            percent_in_target=10.0,
            timestamp="2026-06-11T00:06:00+00:00",
            record_id="recap-abc",
            path=path,
        )
    assert path.read_text() == before
    [loaded] = load_practice_records(path)
    assert loaded.duration_seconds == 30.0
    assert loaded.percent_in_target == 70.0


def test_empty_record_id_mints_a_server_id_and_does_not_dedupe(tmp_path: Path) -> None:
    """An empty record_id is falsy: it falls through to a server-minted id (not
    stored as ""), and two empty-id appends stay distinct — the truthiness guard
    keeps the dedupe key and the stored id from diverging."""
    path = tmp_path / "practice.json"
    a, _ = append_practice_record(
        duration_seconds=10.0,
        percent_in_target=50.0,
        timestamp="2026-06-11T00:00:00+00:00",
        record_id="",
        path=path,
    )
    b, _ = append_practice_record(
        duration_seconds=10.0,
        percent_in_target=50.0,
        timestamp="2026-06-11T00:01:00+00:00",
        record_id="",
        path=path,
    )

    assert a.id and b.id and a.id != ""  # a real minted id, not the empty string
    assert a.id != b.id
    assert len(load_practice_records(path)) == 2


def test_distinct_record_ids_both_persist(tmp_path: Path) -> None:
    """Dedupe keys on the id only — two genuinely different recaps coexist."""
    path = tmp_path / "practice.json"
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
    path = tmp_path / "practice.json"
    keep, _ = append_practice_record(
        duration_seconds=30.0,
        percent_in_target=50.0,
        timestamp="2026-06-09T10:00:00+00:00",
        path=path,
    )
    gone, _ = append_practice_record(
        duration_seconds=40.0,
        percent_in_target=60.0,
        timestamp="2026-06-10T10:00:00+00:00",
        path=path,
    )

    assert delete_practice_record(gone.id, path=path) is True

    remaining = load_practice_records(path)
    assert [r.id for r in remaining] == [keep.id]


def test_delete_unknown_id_reports_false(tmp_path: Path) -> None:
    path = tmp_path / "practice.json"
    append_practice_record(
        duration_seconds=30.0,
        percent_in_target=50.0,
        timestamp="2026-06-09T10:00:00+00:00",
        path=path,
    )

    assert delete_practice_record("nope", path=path) is False
    assert len(load_practice_records(path)) == 1


def test_delete_with_no_file_reports_false(tmp_path: Path) -> None:
    assert delete_practice_record("anything", path=tmp_path / "none.json") is False


def test_delete_warns_when_the_rewrite_drops_malformed_entries(tmp_path: Path, caplog) -> None:
    """Deleting one record rewrites the file from the tolerant-load view —
    the first destructive path through that pattern must say when it is
    about to make a malformed entry's disappearance permanent."""
    import logging

    path = tmp_path / "practice.json"
    rec, _ = append_practice_record(
        duration_seconds=30.0,
        percent_in_target=50.0,
        timestamp="2026-06-09T10:00:00+00:00",
        path=path,
    )
    data = json.loads(path.read_text())
    data.append({"id": "broken", "timestamp": "2026-06-10T10:00:00+00:00"})
    path.write_text(json.dumps(data) + "\n")

    with caplog.at_level(logging.WARNING):
        assert delete_practice_record(rec.id, path=path) is True

    assert "drops 1 malformed entry" in caplog.text
    assert load_practice_records(path) == []


@pytest.mark.parametrize(
    "corrupt",
    [
        pytest.param(lambda body: body + b"x", id="trailing-byte"),
        pytest.param(lambda body: b"[\xff]", id="invalid-utf8"),
        pytest.param(lambda body: b'{"records": []}', id="not-a-list"),
    ],
)
def test_append_after_corruption_moves_the_old_file_aside(tmp_path: Path, corrupt) -> None:
    path = tmp_path / "practice.json"
    for day in ("01", "02", "03"):
        _append_take(path, f"2026-06-{day}T10:00:00+00:00")
    path.write_bytes(corrupt(path.read_bytes()))
    original = path.read_bytes()

    saved = _append_take(path, "2026-06-04T10:00:00+00:00", record_id="new-take")

    assert saved.id == "new-take"
    assert [r.id for r in load_practice_records(path)] == ["new-take"]
    asides = list(tmp_path.glob("practice.json.corrupt-*"))
    assert len(asides) == 1
    assert asides[0].read_bytes() == original


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="needs POSIX permissions enforced")
def test_write_on_an_unreadable_file_is_refused_and_leaves_it_intact(tmp_path: Path) -> None:
    path = tmp_path / "practice.json"
    stored = _append_take(path, "2026-06-01T10:00:00+00:00")
    original = path.read_bytes()
    path.chmod(0o000)
    try:
        with pytest.raises(PermissionError):
            _append_take(path, "2026-06-02T10:00:00+00:00")
        with pytest.raises(PermissionError):
            delete_practice_record(stored.id, path=path)
    finally:
        path.chmod(0o644)

    assert path.read_bytes() == original
    assert list(tmp_path.glob("practice.json.corrupt-*")) == []


@pytest.mark.parametrize(
    ("field", "corrupt"),
    [
        ("context", {"extra": 1}),
        ("context", {"context_version": "take-context-v2", "chant": {"level": 2}}),
        ("context", {"feedback": {"saved_mode": "bogus", "intervals": [], "excluded_frames": 0}}),
        ("segment_scores", [{"segment_id": "a", "extra": 1}]),
        (
            "segment_scores",
            [
                {
                    "segment_id": "a",
                    "percent_within": 40,
                    "median_offset": None,
                    "offset_iqr": None,
                    "scored_seconds": 2,
                    "goal_dwell_s": None,
                    "error_unit": "cents",
                    "eligible": True,
                    "reason": None,
                    "pitch_hz": 1,
                }
            ],
        ),
    ],
)
def test_corrupt_optional_field_preserves_record_on_later_writes(tmp_path, caplog, field, corrupt):
    """A detail this build cannot read lists as null and survives later writes untouched."""
    from vocal_analyzer.web.dto.practice import PracticeRecordView

    path = tmp_path / "practice.json"
    if field == "context":
        context = json.loads(Path("tests/fixtures/web/take_context.json").read_text())
        corrupt = {**context, **corrupt}
    row = {
        "id": "kept",
        "timestamp": "2026-10-19T10:00:00Z",
        "duration_seconds": 5,
        "median_offset": "10",
        "error_unit": "cents",
        field: corrupt,
    }
    path.write_text(json.dumps([row]))
    [record] = load_practice_records(path)
    assert record.id == "kept"
    assert record.median_offset == 10
    assert getattr(record, field) is None
    assert f"Nulling invalid {field}" in caplog.text
    assert PracticeRecordView.from_domain(record).duration_seconds == 5
    append_practice_record(
        path=path, timestamp="later", record_id="new", duration_seconds=2, percent_in_target=None
    )
    assert delete_practice_record("new", path=path) is True
    [stored] = json.loads(path.read_text())
    assert stored["id"] == "kept"
    assert stored["median_offset"] == "10"
    assert stored[field] == corrupt
    assert [r.id for r in load_practice_records(path)] == ["kept"]


def test_append_reports_creation_when_retry_timestamp_is_identical(tmp_path):
    path = tmp_path / "practice.json"
    first, created = append_practice_record(
        path=path,
        timestamp="same",
        record_id="take",
        duration_seconds=5,
        percent_in_target=None,
    )
    assert created is True
    retry, created = append_practice_record(
        path=path,
        timestamp="same",
        record_id="take",
        duration_seconds=5,
        percent_in_target=None,
    )
    assert created is False
    assert first.duration_seconds == retry.duration_seconds == 5
    assert len(json.loads(path.read_text())) == 1
