"""Tests for web session blob + audio persistence."""

from pathlib import Path

from vocal_analyzer.storage.json_storage import JsonStorage
from vocal_analyzer.storage.web_sessions import (
    audio_path_for,
    delete_web_session_dir,
    enforce_retention,
    list_web_session_ids,
    read_web_result,
    session_dir,
    write_web_session,
)

from .test_json_storage import _make_session


def _dummy_audio(tmp_path: Path, name: str = "test.wav") -> Path:
    p = tmp_path / name
    p.write_bytes(b"RIFF" + b"\x00" * 100)
    return p


def _dummy_blob() -> dict:
    return {"analysis": {"pitch": {}}, "timeline": {}, "metrics": []}


def test_write_and_read_round_trip(tmp_path: Path):
    root = tmp_path / "sessions"
    audio = _dummy_audio(tmp_path)
    blob = _dummy_blob()

    write_web_session("sess-1", audio, "recording.wav", blob, root=root)

    result = read_web_result("sess-1", root=root)
    assert result is not None
    assert result["analysis"]["pitch"] == {}

    a = audio_path_for("sess-1", root=root)
    assert a is not None
    assert a.name == "audio.wav"
    assert a.read_bytes() == audio.read_bytes()


def test_write_preserves_extension(tmp_path: Path):
    root = tmp_path / "sessions"
    audio = _dummy_audio(tmp_path, "song.mp3")

    write_web_session("sess-2", audio, "song.mp3", _dummy_blob(), root=root)

    a = audio_path_for("sess-2", root=root)
    assert a is not None
    assert a.suffix == ".mp3"


def test_delete_removes_directory(tmp_path: Path):
    root = tmp_path / "sessions"
    write_web_session(
        "sess-3", _dummy_audio(tmp_path), "x.wav", _dummy_blob(), root=root
    )
    assert session_dir("sess-3", root=root).exists()

    delete_web_session_dir("sess-3", root=root)
    assert not session_dir("sess-3", root=root).exists()


def test_delete_nonexistent_is_noop(tmp_path: Path):
    delete_web_session_dir("no-such-id", root=tmp_path / "sessions")


def test_read_web_result_missing(tmp_path: Path):
    assert read_web_result("missing", root=tmp_path / "sessions") is None


def test_audio_path_for_missing(tmp_path: Path):
    assert audio_path_for("missing", root=tmp_path / "sessions") is None


def test_list_web_session_ids(tmp_path: Path):
    root = tmp_path / "sessions"
    audio = _dummy_audio(tmp_path)
    write_web_session("aaa", audio, "a.wav", _dummy_blob(), root=root)
    write_web_session("bbb", audio, "b.wav", _dummy_blob(), root=root)

    ids = list_web_session_ids(root=root)
    assert ids == {"aaa", "bbb"}


def test_list_web_session_ids_empty(tmp_path: Path):
    assert list_web_session_ids(root=tmp_path / "sessions") == set()


def test_enforce_retention_evicts_oldest(tmp_path: Path):
    root = tmp_path / "sessions"
    storage = JsonStorage(path=tmp_path / "history.json")
    audio = _dummy_audio(tmp_path)

    sessions = []
    for i in range(5):
        s = _make_session(f"s{i}")
        storage.save_session(s)
        write_web_session(s.id, audio, f"f{i}.wav", _dummy_blob(), root=root)
        sessions.append(s)

    evicted = enforce_retention(storage, max_web_sessions=3, root=root)
    assert len(evicted) == 2
    assert evicted[0] == sessions[0].id
    assert evicted[1] == sessions[1].id

    remaining = storage.list_sessions()
    assert len(remaining) == 3
    remaining_ids = {s.id for s in remaining}
    for s in sessions[:2]:
        assert s.id not in remaining_ids
        assert not session_dir(s.id, root=root).exists()
    for s in sessions[2:]:
        assert s.id in remaining_ids
        assert session_dir(s.id, root=root).exists()


def test_enforce_retention_skips_cli_only_sessions(tmp_path: Path):
    root = tmp_path / "sessions"
    storage = JsonStorage(path=tmp_path / "history.json")
    audio = _dummy_audio(tmp_path)

    cli_session = _make_session("cli-only")
    storage.save_session(cli_session)

    for i in range(3):
        s = _make_session(f"web-{i}")
        storage.save_session(s)
        write_web_session(s.id, audio, f"f{i}.wav", _dummy_blob(), root=root)

    evicted = enforce_retention(storage, max_web_sessions=3, root=root)
    assert evicted == []
    assert len(storage.list_sessions()) == 4


def test_enforce_retention_under_cap_is_noop(tmp_path: Path):
    root = tmp_path / "sessions"
    storage = JsonStorage(path=tmp_path / "history.json")
    audio = _dummy_audio(tmp_path)

    s = _make_session("sole")
    storage.save_session(s)
    write_web_session(s.id, audio, "f.wav", _dummy_blob(), root=root)

    evicted = enforce_retention(storage, max_web_sessions=50, root=root)
    assert evicted == []


def test_enforce_retention_exactly_at_cap(tmp_path: Path):
    root = tmp_path / "sessions"
    storage = JsonStorage(path=tmp_path / "history.json")
    audio = _dummy_audio(tmp_path)

    for i in range(3):
        s = _make_session(f"s{i}")
        storage.save_session(s)
        write_web_session(s.id, audio, f"f{i}.wav", _dummy_blob(), root=root)

    evicted = enforce_retention(storage, max_web_sessions=3, root=root)
    assert evicted == []
    assert len(storage.list_sessions()) == 3


def test_session_id_path_traversal_rejected(tmp_path: Path):
    import pytest

    from vocal_analyzer.storage.web_sessions import _validate_session_id

    with pytest.raises(ValueError):
        _validate_session_id("../../etc")
    with pytest.raises(ValueError):
        _validate_session_id("foo/bar")
    with pytest.raises(ValueError):
        _validate_session_id("foo\\bar")

    _validate_session_id("valid-uuid-1234")


def test_write_web_session_cleans_up_on_failure(tmp_path: Path):
    root = tmp_path / "sessions"
    audio = _dummy_audio(tmp_path)

    import pytest

    with pytest.raises(TypeError):
        write_web_session(
            "fail-sess", audio, "test.wav",
            {"unserializable": object()},
            root=root,
        )

    assert not session_dir("fail-sess", root=root).exists()


def test_read_web_result_handles_corrupt_json(tmp_path: Path):
    root = tmp_path / "sessions"
    d = root / "corrupt-sess"
    d.mkdir(parents=True)
    (d / "web_result.json").write_text("{broken json!!")

    result = read_web_result("corrupt-sess", root=root)
    assert result is None


def test_write_includes_schema_version(tmp_path: Path):
    from vocal_analyzer.storage.web_sessions import SCHEMA_VERSION

    root = tmp_path / "sessions"
    audio = _dummy_audio(tmp_path)
    write_web_session("v-test", audio, "x.wav", _dummy_blob(), root=root)

    blob = read_web_result("v-test", root=root)
    assert blob is not None
    assert blob["schema_version"] == SCHEMA_VERSION


def test_read_rejects_legacy_blob_without_version(tmp_path: Path):
    """Legacy blobs must be migrated before reads."""
    import json

    import pytest

    from vocal_analyzer.storage.web_sessions import UnsupportedSchemaVersionError

    root = tmp_path / "sessions"
    d = root / "legacy"
    d.mkdir(parents=True)
    legacy_blob = {"analysis": {"pitch": {}}, "metrics": []}
    (d / "web_result.json").write_text(json.dumps(legacy_blob))

    with pytest.raises(UnsupportedSchemaVersionError) as exc_info:
        read_web_result("legacy", root=root)
    assert exc_info.value.found == "None"
    assert "vocal-analyzer migrate" in str(exc_info.value)


def test_read_rejects_unsupported_schema_version(tmp_path: Path):
    """A future schema_version must surface as an explicit error."""
    import json

    import pytest

    from vocal_analyzer.storage.web_sessions import (
        UnsupportedSchemaVersionError,
    )

    root = tmp_path / "sessions"
    d = root / "future"
    d.mkdir(parents=True)
    future_blob = {"schema_version": "99", "analysis": {}}
    (d / "web_result.json").write_text(json.dumps(future_blob))

    with pytest.raises(UnsupportedSchemaVersionError) as exc_info:
        read_web_result("future", root=root)
    assert exc_info.value.found == "99"


def test_write_drops_caller_supplied_schema_version(tmp_path: Path):
    """Storage owns the schema_version stamp; caller-supplied values lose."""
    from vocal_analyzer.storage.web_sessions import SCHEMA_VERSION

    root = tmp_path / "sessions"
    audio = _dummy_audio(tmp_path)
    write_web_session(
        "wins-test", audio, "x.wav",
        {"schema_version": "999", "analysis": {}},  # caller tries to forge
        root=root,
    )
    blob = read_web_result("wins-test", root=root)
    assert blob is not None
    assert blob["schema_version"] == SCHEMA_VERSION
