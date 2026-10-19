"""Tests for the lightweight practice-record store + endpoints."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from vocal_analyzer.web.practice_records import (
    MAX_RECORDS,
    PracticeRecord,
    append_practice_record,
    delete_practice_record,
    load_practice_records,
)


def test_load_missing_returns_empty(tmp_path: Path) -> None:
    assert load_practice_records(tmp_path / "none.json") == []


def test_append_and_load_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "practice.json"
    rec = append_practice_record(
        duration_seconds=134.0,
        percent_in_target=68.0,
        exercise="pitch-slides",
        median_pitch_hz=158.0,
        median_dispersion_hz=1200.0,
        target_low=145.0,
        target_high=175.0,
        timestamp="2026-06-04T10:00:00+00:00",
        path=path,
    )
    loaded = load_practice_records(path)
    assert len(loaded) == 1
    assert loaded[0].id == rec.id
    assert loaded[0].percent_in_target == 68.0
    assert loaded[0].exercise == "pitch-slides"
    # Every optional float survives the write -> _coerce/_opt_float read cycle.
    assert loaded[0].median_pitch_hz == 158.0
    assert loaded[0].median_dispersion_hz == 1200.0
    assert loaded[0].target_low == 145.0
    assert loaded[0].target_high == 175.0


def test_append_replace_failure_keeps_prior_records_and_cleans_temp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    path = tmp_path / "practice.json"
    first = append_practice_record(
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


def test_append_and_delete_route_through_atomic_writer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vocal_analyzer.storage.atomic import atomic_write_text as real_atomic_write_text
    from vocal_analyzer.web import practice_records

    writes: list[Path] = []

    def tracking_write(path: Path, body: str, *, encoding: str = "utf-8") -> None:
        writes.append(path)
        real_atomic_write_text(path, body, encoding=encoding)

    monkeypatch.setattr(practice_records, "atomic_write_text", tracking_write)
    path = tmp_path / "practice.json"
    record = append_practice_record(
        duration_seconds=10.0,
        percent_in_target=50.0,
        timestamp="2026-06-04T10:00:00+00:00",
        path=path,
    )
    assert delete_practice_record(record.id, path=path) is True

    assert writes == [path, path]


def test_records_load_newest_first(tmp_path: Path) -> None:
    path = tmp_path / "practice.json"
    append_practice_record(
        duration_seconds=10, percent_in_target=50, timestamp="2026-06-01T00:00:00+00:00", path=path
    )
    append_practice_record(
        duration_seconds=10, percent_in_target=60, timestamp="2026-06-03T00:00:00+00:00", path=path
    )
    append_practice_record(
        duration_seconds=10, percent_in_target=70, timestamp="2026-06-02T00:00:00+00:00", path=path
    )
    pcts = [r.percent_in_target for r in load_practice_records(path)]
    assert pcts == [60.0, 70.0, 50.0]  # by timestamp desc


def test_malformed_entries_are_dropped(tmp_path: Path) -> None:
    path = tmp_path / "practice.json"
    path.write_text(
        json.dumps(
            [
                {
                    "id": "ok",
                    "timestamp": "2026-06-01T00:00:00+00:00",
                    "duration_seconds": 5,
                    "percent_in_target": 40,
                },
                {"id": "bad-missing-fields"},  # dropped
                "not-a-dict",  # dropped
            ]
        ),
        encoding="utf-8",
    )
    loaded = load_practice_records(path)
    assert [r.id for r in loaded] == ["ok"]


def test_malformed_file_returns_empty(tmp_path: Path) -> None:
    path = tmp_path / "practice.json"
    path.write_text("{not json", encoding="utf-8")
    assert load_practice_records(path) == []


def test_garbage_optional_field_is_nulled_not_dropped(tmp_path: Path) -> None:
    # A record with valid required fields but a garbage optional value is kept,
    # with the bad field coerced to None (the _opt_float recovery path) — not
    # dropped wholesale.
    path = tmp_path / "practice.json"
    path.write_text(
        json.dumps(
            [
                {
                    "id": "ok",
                    "timestamp": "2026-06-01T00:00:00+00:00",
                    "duration_seconds": 5,
                    "percent_in_target": 40,
                    "median_pitch_hz": "oops",
                },
            ]
        ),
        encoding="utf-8",
    )
    loaded = load_practice_records(path)
    assert [r.id for r in loaded] == ["ok"]
    assert loaded[0].median_pitch_hz is None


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


def test_record_rejects_unpaired_target_band() -> None:
    with pytest.raises(ValueError, match="together"):
        PracticeRecord(
            id="x", timestamp="t", duration_seconds=1.0, percent_in_target=2.0, target_low=145.0
        )


def test_record_rejects_inverted_target_band() -> None:
    with pytest.raises(ValueError, match="greater"):
        PracticeRecord(
            id="x",
            timestamp="t",
            duration_seconds=1.0,
            percent_in_target=2.0,
            target_low=200.0,
            target_high=150.0,
        )


def test_corrupt_band_record_dropped_on_load(tmp_path: Path) -> None:
    # An inverted band is corrupt; load drops it (via _coerce) but keeps the rest.
    path = tmp_path / "practice.json"
    path.write_text(
        json.dumps(
            [
                {
                    "id": "good",
                    "timestamp": "2026-06-02T00:00:00+00:00",
                    "duration_seconds": 5,
                    "percent_in_target": 40,
                    "target_low": 145,
                    "target_high": 175,
                },
                {
                    "id": "inverted",
                    "timestamp": "2026-06-01T00:00:00+00:00",
                    "duration_seconds": 5,
                    "percent_in_target": 40,
                    "target_low": 200,
                    "target_high": 150,
                },
            ]
        ),
        encoding="utf-8",
    )
    assert [r.id for r in load_practice_records(path)] == ["good"]


def test_practice_record_to_dict_shape() -> None:
    rec = PracticeRecord(id="x", timestamp="t", duration_seconds=1.0, percent_in_target=2.0)
    d = rec.to_dict()
    assert set(d) == {
        "id",
        "timestamp",
        "duration_seconds",
        "percent_in_target",
        "exercise",
        "exercise_id",
        "exercise_adherence",
        "dispersion_estimator",
        "retention_dropped_count",
        "median_pitch_hz",
        "median_dispersion_hz",
        "target_low",
        "target_high",
        "session_id",
        "self_rating",
        "feedback_mode",
        "stage_kind",
        "plan_id",
    }


def test_guided_session_fields_roundtrip(tmp_path: Path) -> None:
    """self_rating / feedback_mode / stage_kind / plan_id persist across a save."""
    path = tmp_path / "practice_records.json"
    append_practice_record(
        duration_seconds=42.0,
        percent_in_target=71.0,
        self_rating=4,
        feedback_mode="glance",
        stage_kind="drill",
        plan_id="guided-bright",
        timestamp="2026-07-01T00:00:00+00:00",
        path=path,
    )

    [record] = load_practice_records(path)

    assert record.self_rating == 4
    assert record.feedback_mode == "glance"
    assert record.stage_kind == "drill"
    assert record.plan_id == "guided-bright"


def test_legacy_records_without_guided_fields_load_as_none(tmp_path: Path) -> None:
    """A record written before the guided fields existed stays loadable, with
    every new field defaulting to None."""
    path = tmp_path / "practice_records.json"
    path.write_text(
        '[{"id": "old", "timestamp": "2026-06-01T00:00:00+00:00", '
        '"duration_seconds": 12, "percent_in_target": 40}]',
        encoding="utf-8",
    )

    [record] = load_practice_records(path)

    assert record.self_rating is None
    assert record.feedback_mode is None
    assert record.stage_kind is None
    assert record.plan_id is None


def test_out_of_range_self_rating_is_nulled_not_fatal_on_load(tmp_path: Path) -> None:
    """A corrupt self_rating costs the field, never the record: the rating is
    nulled (logged) and the rest of the summary survives — the same
    drop-the-field treatment target_low/high get via _opt_float."""
    path = tmp_path / "practice_records.json"
    path.write_text(
        '[{"id": "bad-rating", "timestamp": "2026-06-01T00:00:00+00:00", '
        '"duration_seconds": 12, "percent_in_target": 40, "self_rating": 9},'
        '{"id": "ok", "timestamp": "2026-06-02T00:00:00+00:00", '
        '"duration_seconds": 12, "percent_in_target": 40, "self_rating": 3}]',
        encoding="utf-8",
    )

    loaded = load_practice_records(path)

    assert [r.id for r in loaded] == ["ok", "bad-rating"]
    assert loaded[0].self_rating == 3
    assert loaded[1].self_rating is None
    assert loaded[1].percent_in_target == 40.0  # the record itself survives


def test_non_finite_self_rating_does_not_brick_the_store(tmp_path: Path) -> None:
    """json.loads accepts bare Infinity/NaN; int(inf) raises OverflowError,
    which the tolerant loader must absorb (one corrupt field previously crashed
    every GET *and* every future save, since appends load under the lock)."""
    path = tmp_path / "practice_records.json"
    path.write_text(
        '[{"id": "inf", "timestamp": "2026-06-01T00:00:00+00:00", '
        '"duration_seconds": 12, "percent_in_target": 40, "self_rating": Infinity},'
        '{"id": "nan", "timestamp": "2026-06-02T00:00:00+00:00", '
        '"duration_seconds": 12, "percent_in_target": 40, "self_rating": NaN},'
        '{"id": "ok", "timestamp": "2026-06-03T00:00:00+00:00", '
        '"duration_seconds": 12, "percent_in_target": 40}]',
        encoding="utf-8",
    )

    loaded = load_practice_records(path)

    assert [r.id for r in loaded] == ["ok", "nan", "inf"]
    assert all(r.self_rating is None for r in loaded)
    # The store still accepts new writes (the append path loads under its lock).
    append_practice_record(
        duration_seconds=10.0,
        percent_in_target=50.0,
        self_rating=2,
        timestamp="2026-06-04T00:00:00+00:00",
        path=path,
    )
    assert load_practice_records(path)[0].self_rating == 2


def test_non_finite_target_band_costs_the_band_not_the_record(tmp_path: Path) -> None:
    """json.loads accepts Infinity/NaN band edges. Infinity used to kill the
    whole record in the ordering check; NaN used to sneak PAST it (NaN
    comparisons are False) into the client. Both now drop the band as a pair
    and keep the record."""
    path = tmp_path / "practice_records.json"
    path.write_text(
        '[{"id": "inf-low", "timestamp": "t1", "duration_seconds": 5, '
        '"percent_in_target": 40, "target_low": Infinity, "target_high": 200},'
        '{"id": "nan-low", "timestamp": "t2", "duration_seconds": 5, '
        '"percent_in_target": 40, "target_low": NaN, "target_high": 200},'
        '{"id": "good", "timestamp": "t3", "duration_seconds": 5, '
        '"percent_in_target": 40, "target_low": 145, "target_high": 175}]',
        encoding="utf-8",
    )

    by_id = {r.id: r for r in load_practice_records(path)}

    assert set(by_id) == {"inf-low", "nan-low", "good"}, "every record survives"
    assert by_id["inf-low"].target_low is None and by_id["inf-low"].target_high is None
    assert by_id["nan-low"].target_low is None and by_id["nan-low"].target_high is None
    assert by_id["good"].target_low == 145.0 and by_id["good"].target_high == 175.0


def test_opt_int_coercion_edges(tmp_path: Path) -> None:
    """The self_rating coercion vocabulary: integer-valued floats and integer
    strings coerce (JSON round-trip artifacts); bools, non-integral floats, and
    junk drop to None with the record kept."""
    path = tmp_path / "practice_records.json"
    path.write_text(
        '[{"id": "float", "timestamp": "t1", "duration_seconds": 1, '
        '"percent_in_target": 1, "self_rating": 4.0},'
        '{"id": "string", "timestamp": "t2", "duration_seconds": 1, '
        '"percent_in_target": 1, "self_rating": "4"},'
        '{"id": "fraction", "timestamp": "t3", "duration_seconds": 1, '
        '"percent_in_target": 1, "self_rating": 4.7},'
        '{"id": "bool", "timestamp": "t4", "duration_seconds": 1, '
        '"percent_in_target": 1, "self_rating": true},'
        '{"id": "junk", "timestamp": "t5", "duration_seconds": 1, '
        '"percent_in_target": 1, "self_rating": "many"}]',
        encoding="utf-8",
    )

    by_id = {r.id: r for r in load_practice_records(path)}

    assert len(by_id) == 5, "every record survives its corrupt-or-coercible rating"
    assert by_id["float"].self_rating == 4
    assert by_id["string"].self_rating == 4
    assert by_id["fraction"].self_rating is None
    assert by_id["bool"].self_rating is None
    assert by_id["junk"].self_rating is None


def test_record_rejects_out_of_range_self_rating() -> None:
    with pytest.raises(ValueError, match="self_rating"):
        PracticeRecord(
            id="x",
            timestamp="t",
            duration_seconds=1.0,
            percent_in_target=2.0,
            self_rating=0,
        )


def test_session_id_roundtrips(tmp_path):
    """A record saved with its full-analysis session id keeps it on load."""
    path = tmp_path / "practice_records.json"
    append_practice_record(
        duration_seconds=30.0,
        percent_in_target=80.0,
        session_id="abc12345",
        timestamp="2026-06-11T00:00:00+00:00",
        path=path,
    )

    [record] = load_practice_records(path)

    assert record.session_id == "abc12345"
    assert record.to_dict()["session_id"] == "abc12345"


def test_records_without_session_id_load_as_none(tmp_path):
    """Pre-link records (no session_id key on disk) stay loadable."""
    path = tmp_path / "practice_records.json"
    path.write_text(
        '[{"id": "r1", "timestamp": "2026-06-10T00:00:00+00:00", '
        '"duration_seconds": 10, "percent_in_target": 50}]',
        encoding="utf-8",
    )

    [record] = load_practice_records(path)

    assert record.session_id is None


def test_duplicate_record_id_append_is_a_noop(tmp_path: Path) -> None:
    """A retried Save (same client-minted record_id) must not duplicate the row.

    The store no-ops on the second append and returns the already-stored record,
    so one row survives — the server-side source of truth for #341 idempotency.
    """
    path = tmp_path / "practice.json"
    first = append_practice_record(
        duration_seconds=30.0,
        percent_in_target=70.0,
        session_id="sess-1",
        timestamp="2026-06-11T00:00:00+00:00",
        record_id="recap-abc",
        path=path,
    )

    # The retry carries the same id but (plausibly) different stamps/payload —
    # the dedupe keys on the id alone and keeps the first write verbatim.
    second = append_practice_record(
        duration_seconds=999.0,
        percent_in_target=10.0,
        session_id="sess-1",
        timestamp="2026-06-11T00:05:00+00:00",
        record_id="recap-abc",
        path=path,
    )

    loaded = load_practice_records(path)
    assert len(loaded) == 1
    assert loaded[0].id == "recap-abc"
    # The stored record is the FIRST write, untouched by the retry's payload.
    assert second == first
    assert loaded[0].duration_seconds == 30.0
    assert loaded[0].percent_in_target == 70.0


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

    kept = append_practice_record(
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


def test_duplicate_record_id_with_divergent_payload_is_logged(tmp_path: Path, caplog) -> None:
    """A true retry (same payload) no-ops silently; an id reused by a DIFFERENT
    recap is misuse, not a retry — discarding it must be logged so a
    vanished-but-"saved" session is debuggable, never a silent drop."""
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

    # Same id, genuinely different summary: a collision/misuse — logged.
    with caplog.at_level(logging.WARNING):
        append_practice_record(
            duration_seconds=999.0,
            percent_in_target=10.0,
            timestamp="2026-06-11T00:06:00+00:00",
            record_id="recap-abc",
            path=path,
        )
    assert "recap-abc" in caplog.text
    assert "different payload" in caplog.text
    # First write wins verbatim: one row, still the original payload.
    [loaded] = load_practice_records(path)
    assert loaded.duration_seconds == 30.0
    assert loaded.percent_in_target == 70.0


def test_empty_record_id_mints_a_server_id_and_does_not_dedupe(tmp_path: Path) -> None:
    """An empty record_id is falsy: it falls through to a server-minted id (not
    stored as ""), and two empty-id appends stay distinct — the truthiness guard
    keeps the dedupe key and the stored id from diverging."""
    path = tmp_path / "practice.json"
    a = append_practice_record(
        duration_seconds=10.0,
        percent_in_target=50.0,
        timestamp="2026-06-11T00:00:00+00:00",
        record_id="",
        path=path,
    )
    b = append_practice_record(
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
    keep = append_practice_record(
        duration_seconds=30.0,
        percent_in_target=50.0,
        timestamp="2026-06-09T10:00:00+00:00",
        path=path,
    )
    gone = append_practice_record(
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
    rec = append_practice_record(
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


def test_bandless_take_roundtrips_with_null_percent(tmp_path: Path) -> None:
    """A take practiced with no pitch band targeted (tracking-only profile)
    stores percent_in_target=None — an honest "nothing to score against",
    never a fabricated 0%."""
    path = tmp_path / "practice.json"
    rec = append_practice_record(
        duration_seconds=90.0,
        percent_in_target=None,
        exercise="free practice",
        median_pitch_hz=170.0,
        median_dispersion_hz=None,
        timestamp="2026-07-17T10:00:00+00:00",
        path=path,
    )
    loaded = load_practice_records(path)
    assert len(loaded) == 1
    assert loaded[0].id == rec.id
    assert loaded[0].percent_in_target is None
    assert loaded[0].median_pitch_hz == 170.0
    assert loaded[0].target_low is None and loaded[0].target_high is None


def test_legacy_record_missing_percent_loads_as_none(tmp_path: Path) -> None:
    """percent_in_target used to be required; a record without it (or with a
    corrupt value) now loads with the field nulled rather than the whole
    record dropped."""
    path = tmp_path / "practice.json"
    path.write_text(
        json.dumps(
            [
                {
                    "id": "nopct",
                    "timestamp": "2026-07-17T10:00:00+00:00",
                    "duration_seconds": 60.0,
                },
                {
                    "id": "badpct",
                    "timestamp": "2026-07-17T09:00:00+00:00",
                    "duration_seconds": 45.0,
                    "percent_in_target": "not-a-number",
                },
            ]
        ),
        encoding="utf-8",
    )
    loaded = load_practice_records(path)
    assert [r.id for r in loaded] == ["nopct", "badpct"]
    assert all(r.percent_in_target is None for r in loaded)


def _append_take(path: Path, timestamp: str, record_id: str | None = None) -> PracticeRecord:
    return append_practice_record(
        duration_seconds=30.0,
        percent_in_target=50.0,
        timestamp=timestamp,
        path=path,
        record_id=record_id,
    )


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


@pytest.mark.skipif(
    os.name == "nt" or os.geteuid() == 0, reason="needs POSIX permissions enforced"
)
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


def test_invalid_utf8_file_loads_as_empty(tmp_path: Path) -> None:
    path = tmp_path / "practice.json"
    path.write_bytes(b"[\xff]")
    assert load_practice_records(path) == []


def test_shared_record_coercion_logs_invalid_rating(caplog):
    from vocal_analyzer.models.coercion import opt_int, opt_rating

    assert opt_int(True) is None
    assert opt_rating(6, field="self_rating") is None
    assert "Nulling out-of-range self_rating 6" in caplog.text
