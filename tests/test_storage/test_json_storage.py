"""Tests for JSON storage backend."""

from pathlib import Path

from vocal_analyzer.models.results import (
    AnalysisResult,
    AudioInfo,
    FormantResult,
    HarmonicityResult,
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


def test_empty_storage(tmp_path: Path):
    storage = JsonStorage(path=tmp_path / "history.json")
    assert storage.list_sessions() == []
    assert storage.get_latest() == []
