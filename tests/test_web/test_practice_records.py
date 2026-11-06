"""Tests for loading the lightweight practice-record store."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from vocal_analyzer.storage.practice_db import PracticeHistoryUnreadableError
from vocal_analyzer.web.practice_record import PracticeRecord
from vocal_analyzer.web.practice_records import (
    append_practice_record,
    delete_practice_record,
    load_practice_records,
)


def test_load_missing_returns_empty(tmp_path: Path) -> None:
    assert load_practice_records(tmp_path / "none.db") == []


def test_append_and_load_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "practice.db"
    rec, _ = append_practice_record(
        record_id="7ec0bd00-0000-4000-8000-000000000001",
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


def test_records_load_newest_first(tmp_path: Path) -> None:
    path = tmp_path / "practice.db"
    append_practice_record(
        record_id="7ec0bd00-0000-4000-8000-000000000002",
        duration_seconds=10, percent_in_target=50, timestamp="2026-06-01T00:00:00+00:00", path=path
    )
    append_practice_record(
        record_id="7ec0bd00-0000-4000-8000-000000000003",
        duration_seconds=10, percent_in_target=60, timestamp="2026-06-03T00:00:00+00:00", path=path
    )
    append_practice_record(
        record_id="7ec0bd00-0000-4000-8000-000000000004",
        duration_seconds=10, percent_in_target=70, timestamp="2026-06-02T00:00:00+00:00", path=path
    )
    pcts = [r.percent_in_target for r in load_practice_records(path)]
    assert pcts == [60.0, 70.0, 50.0]  # by timestamp desc


def test_malformed_entries_are_dropped(tmp_path: Path) -> None:
    path = tmp_path / "practice.db"
    path.with_name("practice_records.json").write_text(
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


@pytest.mark.parametrize(
    "body", [b"{not json", b"[\xff]", b'{"records": []}'], ids=["syntax", "utf8", "not-a-list"]
)
def test_unreadable_former_records_file_imports_nothing_until_fixed(tmp_path: Path, body) -> None:
    path = tmp_path / "practice.db"
    former = path.with_name("practice_records.json")
    former.write_bytes(body)

    with pytest.raises(PracticeHistoryUnreadableError, match=r"practice_records\.json"):
        load_practice_records(path)
    assert former.read_bytes() == body

    former.write_text(
        '[{"id": "kept", "timestamp": "2026-06-01T00:00:00Z", "duration_seconds": 1}]'
    )
    assert [record.id for record in load_practice_records(path)] == ["kept"]


def test_garbage_optional_field_is_nulled_not_dropped(tmp_path: Path) -> None:
    # A record with valid required fields but a garbage optional value is kept,
    # with the bad field coerced to None (the _opt_float recovery path) — not
    # dropped wholesale.
    path = tmp_path / "practice.db"
    path.with_name("practice_records.json").write_text(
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
    path = tmp_path / "practice.db"
    path.with_name("practice_records.json").write_text(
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


def test_legacy_record_details_load_as_null_alongside_new_record(tmp_path):
    path = tmp_path / "practice.db"
    path.with_name("practice_records.json").write_text('[{"id":"old","timestamp":"t0","duration_seconds":1}]')
    append_practice_record(path=path, timestamp="t1", record_id="new", duration_seconds=2,
                           percent_in_target=None, error_unit="hz", median_offset=10)
    new, old = load_practice_records(path)
    assert new.median_offset == 10 and new.error_unit == "hz"
    assert old.error_unit is None and old.median_offset is None and old.offset_iqr is None
    assert old.scored_seconds is None and old.segment_scores is None and old.phrase_text is None
    assert old.chain_vowel is None and old.chain_index is None and old.chain_step is None
    assert old.context is None


def test_guided_session_fields_roundtrip(tmp_path: Path) -> None:
    """self_rating / feedback_mode / stage_kind / plan_id persist across a save."""
    path = tmp_path / "practice.db"
    append_practice_record(
        record_id="7ec0bd00-0000-4000-8000-000000000005",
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
    path = tmp_path / "practice.db"
    path.with_name("practice_records.json").write_text(
        '[{"id": "old", "timestamp": "2026-06-01T00:00:00+00:00", '
        '"duration_seconds": 12, "percent_in_target": 40}]',
        encoding="utf-8",
    )

    [record] = load_practice_records(path)

    assert record.self_rating is None
    assert record.feedback_mode is None
    assert record.stage_kind is None
    assert record.plan_id is None


def test_a_resonance_target_take_saved_with_a_band_still_loads(tmp_path: Path) -> None:
    """Resonance Target takes once carried a band around the saved resonance; such a record
    still loads with its band, exercise and plan as stored."""
    path = tmp_path / "practice.db"
    path.with_name("practice_records.json").write_text(
        '[{"id": "older-resonance", "timestamp": "2026-10-20T09:00:00+00:00", '
        '"duration_seconds": 30, "percent_in_target": 55, "exercise": "Resonance Target", '
        '"exercise_id": "resonance-target", "median_dispersion_hz": 1105, '
        '"target_low": 1000, "target_high": 1240, "stage_kind": "drill", '
        '"plan_id": "guided-bright"}]',
        encoding="utf-8",
    )

    [record] = load_practice_records(path)

    assert record.exercise_id == "resonance-target"
    assert (record.target_low, record.target_high) == (1000.0, 1240.0)
    assert record.percent_in_target == 55.0
    assert record.median_dispersion_hz == 1105.0
    assert record.plan_id == "guided-bright"


def test_out_of_range_self_rating_is_nulled_not_fatal_on_load(tmp_path: Path) -> None:
    """A corrupt self_rating costs the field, never the record: the rating is
    nulled (logged) and the rest of the summary survives — the same
    drop-the-field treatment target_low/high get via _opt_float."""
    path = tmp_path / "practice.db"
    path.with_name("practice_records.json").write_text(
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
    path = tmp_path / "practice.db"
    path.with_name("practice_records.json").write_text(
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
        record_id="7ec0bd00-0000-4000-8000-000000000006",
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
    path = tmp_path / "practice.db"
    path.with_name("practice_records.json").write_text(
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
    path = tmp_path / "practice.db"
    path.with_name("practice_records.json").write_text(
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


def test_bandless_take_roundtrips_with_null_percent(tmp_path: Path) -> None:
    """A take practiced with no pitch band targeted (tracking-only profile)
    stores percent_in_target=None — an honest "nothing to score against",
    never a fabricated 0%."""
    path = tmp_path / "practice.db"
    rec, _ = append_practice_record(
        record_id="7ec0bd00-0000-4000-8000-000000000008",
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
    path = tmp_path / "practice.db"
    path.with_name("practice_records.json").write_text(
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


def test_shared_record_coercion_logs_invalid_rating(caplog):
    from vocal_analyzer.models.coercion import opt_int, opt_rating

    assert opt_int(True) is None
    assert opt_rating(6, field="self_rating") is None
    assert "Nulling out-of-range self_rating 6" in caplog.text


def test_oversized_context_anchor_loads_as_null_without_losing_records(tmp_path):
    path = tmp_path / "practice.db"
    context = json.loads(Path("tests/fixtures/web/take_context.json").read_text())
    context["target"]["anchor_hz"] = 10**400
    path.with_name("practice_records.json").write_text(json.dumps([
        {"id": "corrupt", "timestamp": "2026-10-19T10:00:00Z", "duration_seconds": 5,
         "context": context},
        {"id": "kept", "timestamp": "2026-10-19T10:00:00Z", "duration_seconds": 7},
    ]))
    corrupt, kept = load_practice_records(path)
    assert corrupt.id == "corrupt"
    assert corrupt.context is None
    assert corrupt.duration_seconds == 5
    assert kept.id == "kept"
    assert kept.duration_seconds == 7


def test_committed_delete_survives_a_fresh_process(tmp_path: Path) -> None:
    import subprocess
    import sys

    path = tmp_path / "practice.db"
    append_practice_record(
        duration_seconds=3, percent_in_target=None, timestamp="2026-10-19T00:00:00Z",
        record_id="deleted", path=path,
    )
    assert delete_practice_record("deleted", path)
    restarted = subprocess.run(
        [sys.executable, "-c", """
import sys
from pathlib import Path
from vocal_analyzer.web.practice_records import append_practice_record, PracticeRecordDeletedError
try:
    append_practice_record(duration_seconds=3, percent_in_target=None,
        timestamp="2026-10-19T00:00:00Z", record_id="deleted", path=Path(sys.argv[1]))
except PracticeRecordDeletedError:
    print("deleted")
""", str(path)], capture_output=True, text=True, check=True,
    )
    assert restarted.stdout.strip() == "deleted"
    assert load_practice_records(path) == []
    append_practice_record(
        duration_seconds=4, percent_in_target=None, timestamp="2026-10-19T00:00:00Z",
        record_id="new", path=path,
    )
    assert [record.id for record in load_practice_records(path)] == ["new"]
    assert not (tmp_path / "practice_deleted_ids.json").exists()
