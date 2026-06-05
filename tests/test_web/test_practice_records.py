"""Tests for the lightweight practice-record store + endpoints."""

from __future__ import annotations

import json
from pathlib import Path

from vocal_analyzer.web.practice_records import (
    MAX_RECORDS,
    PracticeRecord,
    append_practice_record,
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
    assert loaded[0].target_high == 175.0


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
        json.dumps([
            {"id": "ok", "timestamp": "2026-06-01T00:00:00+00:00", "duration_seconds": 5,
             "percent_in_target": 40},
            {"id": "bad-missing-fields"},  # dropped
            "not-a-dict",  # dropped
        ]),
        encoding="utf-8",
    )
    loaded = load_practice_records(path)
    assert [r.id for r in loaded] == ["ok"]


def test_malformed_file_returns_empty(tmp_path: Path) -> None:
    path = tmp_path / "practice.json"
    path.write_text("{not json", encoding="utf-8")
    assert load_practice_records(path) == []


def test_records_capped_at_max(tmp_path: Path) -> None:
    path = tmp_path / "practice.json"
    for i in range(MAX_RECORDS + 5):
        append_practice_record(
            duration_seconds=1,
            percent_in_target=1,
            timestamp=f"2026-06-04T00:00:{i % 60:02d}+00:00",
            record_id=f"r{i}",
            path=path,
        )
    assert len(load_practice_records(path)) == MAX_RECORDS


def test_practice_record_to_dict_shape() -> None:
    rec = PracticeRecord(
        id="x", timestamp="t", duration_seconds=1.0, percent_in_target=2.0
    )
    d = rec.to_dict()
    assert set(d) == {
        "id", "timestamp", "duration_seconds", "percent_in_target", "exercise",
        "median_pitch_hz", "median_dispersion_hz", "target_low", "target_high",
    }
