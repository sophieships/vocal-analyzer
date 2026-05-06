"""Tests for JSON storage backend."""

from pathlib import Path

from vocal_analyzer.models.results import (
    AnalysisResult,
    AudioInfo,
    FormantAggregate,
    FormantResult,
    HarmonicityResult,
    PerVowelFormantAnalysis,
    PitchResult,
    WholeRecordingFormantAnalysis,
)
from vocal_analyzer.models.session import Session
from vocal_analyzer.storage.json_storage import JsonStorage


def _make_session(label: str = "test") -> Session:
    result = AnalysisResult(
        audio_info=AudioInfo(
            duration_seconds=5.0,
            sample_rate=44100,
            num_channels=1,
            file_path="/tmp/test.wav",
        ),
        pitch=PitchResult(
            mean=180.0, median=178.5, min=150.0, max=220.0,
            std_dev=25.0, range=70.0, percentage_voiced=0.85,
        ),
        formants=FormantResult(
            whole_recording=WholeRecordingFormantAnalysis(
                f1_median=550.0,
                f2_median=1650.0,
                f3_median=2800.0,
                num_voiced_frames=100,
            ),
        ),
        harmonicity=HarmonicityResult(mean_hnr_db=22.5),
    )
    return Session.from_result(result, label=label)


def _make_per_vowel_only_session(label: str = "test") -> Session:
    result = AnalysisResult(
        audio_info=AudioInfo(
            duration_seconds=5.0,
            sample_rate=44100,
            num_channels=1,
            file_path="/tmp/test.wav",
        ),
        pitch=PitchResult(
            mean=180.0, median=178.5, min=150.0, max=220.0,
            std_dev=25.0, range=70.0, percentage_voiced=0.85,
        ),
        formants=FormantResult(
            per_vowel=PerVowelFormantAnalysis(
                aggregate=FormantAggregate(
                    f1_median=560.0,
                    f2_median=1710.0,
                    f3_median=2820.0,
                ),
            ),
        ),
        harmonicity=HarmonicityResult(mean_hnr_db=22.5),
    )
    return Session.from_result(result, label=label)


def test_save_and_list(tmp_path: Path):
    storage = JsonStorage(path=tmp_path / "history.json")
    session = _make_session("session 1")
    storage.save_session(session)

    sessions = storage.list_sessions()
    assert len(sessions) == 1
    assert sessions[0].label == "session 1"


def test_list_order_is_newest_first(tmp_path: Path):
    storage = JsonStorage(path=tmp_path / "history.json")
    s1 = _make_session("first")
    s2 = _make_session("second")
    storage.save_session(s1)
    storage.save_session(s2)

    sessions = storage.list_sessions()
    assert sessions[0].label == "second"
    assert sessions[1].label == "first"


def test_save_and_list_per_vowel_only_session(tmp_path: Path):
    storage = JsonStorage(path=tmp_path / "history.json")
    session = _make_per_vowel_only_session("per-vowel only")
    storage.save_session(session)

    sessions = storage.list_sessions()

    assert len(sessions) == 1
    assert sessions[0].label == "per-vowel only"
    assert sessions[0].result.formants.whole_recording is None
    assert sessions[0].result.formants.per_vowel is not None
    assert sessions[0].result.formants.f2_median == 1710.0


def test_list_with_limit(tmp_path: Path):
    storage = JsonStorage(path=tmp_path / "history.json")
    for i in range(5):
        storage.save_session(_make_session(f"session {i}"))

    sessions = storage.list_sessions(limit=2)
    assert len(sessions) == 2


def test_get_session_by_id(tmp_path: Path):
    storage = JsonStorage(path=tmp_path / "history.json")
    session = _make_session("findme")
    storage.save_session(session)

    found = storage.get_session(session.id)
    assert found is not None
    assert found.label == "findme"


def test_get_session_by_prefix(tmp_path: Path):
    storage = JsonStorage(path=tmp_path / "history.json")
    session = _make_session("prefix")
    storage.save_session(session)

    found = storage.get_session(session.id[:8])
    assert found is not None
    assert found.id == session.id


def test_get_session_not_found(tmp_path: Path):
    storage = JsonStorage(path=tmp_path / "history.json")
    assert storage.get_session("nonexistent") is None


def test_session_round_trip_preserves_goal_profile(tmp_path: Path) -> None:
    """A non-default goal_profile must survive Session save -> reload."""
    storage = JsonStorage(path=tmp_path / "history.json")
    session = _make_session("profile-test")
    session.result.goal_profile = "masculine_reference"
    storage.save_session(session)

    reloaded = storage.get_session(session.id)
    assert reloaded is not None
    assert reloaded.result.goal_profile == "masculine_reference"


def test_empty_storage(tmp_path: Path):
    storage = JsonStorage(path=tmp_path / "history.json")
    assert storage.list_sessions() == []
    assert storage.get_latest() == []


def test_delete_session_removes_row(tmp_path: Path):
    storage = JsonStorage(path=tmp_path / "history.json")
    s1 = _make_session("keep")
    s2 = _make_session("remove")
    storage.save_session(s1)
    storage.save_session(s2)

    assert storage.delete_session(s2.id) is True
    remaining = storage.list_sessions()
    assert len(remaining) == 1
    assert remaining[0].id == s1.id


def test_delete_session_returns_false_when_absent(tmp_path: Path):
    storage = JsonStorage(path=tmp_path / "history.json")
    storage.save_session(_make_session("only"))

    assert storage.delete_session("nonexistent-id") is False
    assert len(storage.list_sessions()) == 1


def test_atomic_write_leaves_no_tmp_file(tmp_path: Path):
    storage = JsonStorage(path=tmp_path / "history.json")
    storage.save_session(_make_session("a"))

    tmp_file = tmp_path / "history.json.tmp"
    assert not tmp_file.exists()
    assert storage.path.exists()


def test_save_writes_schema_version(tmp_path: Path):
    import json

    from vocal_analyzer.models.session import SCHEMA_VERSION

    storage = JsonStorage(path=tmp_path / "history.json")
    storage.save_session(_make_session("versioned"))

    raw = json.loads(storage.path.read_text())
    assert len(raw) == 1
    assert raw[0]["schema_version"] == SCHEMA_VERSION


def test_load_rejects_legacy_row_without_schema_version(tmp_path: Path):
    """Legacy history rows must be migrated before reads."""
    import json

    import pytest

    from vocal_analyzer.models.session import UnsupportedSchemaVersionError

    storage = JsonStorage(path=tmp_path / "history.json")
    session = _make_session("legacy")
    storage.save_session(session)

    # Strip the field as if the file came from an earlier version.
    raw = json.loads(storage.path.read_text())
    for row in raw:
        row.pop("schema_version", None)
    storage.path.write_text(json.dumps(raw))

    with pytest.raises(UnsupportedSchemaVersionError) as exc_info:
        storage.list_sessions()
    assert exc_info.value.found == "None"
    assert "vocal-analyzer migrate" in str(exc_info.value)


def test_load_rejects_unsupported_schema_version(tmp_path: Path):
    """A history.json row with a future schema_version must raise."""
    import json

    import pytest

    from vocal_analyzer.models.session import UnsupportedSchemaVersionError

    storage = JsonStorage(path=tmp_path / "history.json")
    session = _make_session("future")
    storage.save_session(session)

    raw = json.loads(storage.path.read_text())
    for row in raw:
        row["schema_version"] = "99"
    storage.path.write_text(json.dumps(raw))

    with pytest.raises(UnsupportedSchemaVersionError) as exc_info:
        storage.list_sessions()
    assert exc_info.value.found == "99"


def test_atomic_write_preserves_data_on_replace_failure(
    tmp_path: Path, monkeypatch,
):
    import os as _os

    import pytest

    storage = JsonStorage(path=tmp_path / "history.json")
    storage.save_session(_make_session("original"))
    original_data = storage.path.read_text()

    def failing_replace(src, dst):
        raise OSError("simulated disk failure")

    monkeypatch.setattr(_os, "replace", failing_replace)

    with pytest.raises(OSError, match="simulated disk failure"):
        storage.save_session(_make_session("should-fail"))

    monkeypatch.undo()
    assert storage.path.read_text() == original_data
    assert len(storage.list_sessions()) == 1
