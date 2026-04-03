"""Tests for the FastAPI web API."""

from __future__ import annotations

from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from vocal_analyzer.web import api
from vocal_analyzer.web.app import create_app


class _FakeAnalysisResult:
    def to_dict(self) -> dict:
        return {
            "pitch": {"mean": 205.0, "std_dev": 32.0},
            "formants": {
                "whole_recording": {
                    "f1_median": 620.0,
                    "f2_median": 1820.0,
                    "f3_median": 3010.0,
                }
            },
            "harmonicity": {"mean_hnr_db": 27.0},
            "audio_info": {"file_path": "synthetic.wav"},
        }


class _FakeTimeline:
    def __init__(self) -> None:
        self.word_segments = []

    def to_dict(self) -> dict:
        return {
            "duration": 1.5,
            "pitch_contour": [[0.1, 205.0]],
            "formant_tracks": [[0.1, 620.0, 1820.0, 3010.0]],
            "intensity_contour": [[0.1, 70.0]],
            "waveform_samples": [0.1, 0.3, 0.2],
            "waveform_sample_rate": 100.0,
            "word_segments": [segment.to_dict() for segment in self.word_segments],
        }


@pytest.fixture
def client(tmp_path, monkeypatch):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()

    monkeypatch.setattr(api, "_upload_dir", upload_dir)
    monkeypatch.setattr(api, "_jobs", {})

    def _run_inline(fn, *args, **kwargs):
        fn(*args, **kwargs)
        return SimpleNamespace(result=lambda: None)

    monkeypatch.setattr(api._executor, "submit", _run_inline)

    with TestClient(create_app()) as test_client:
        yield test_client


def _patch_analysis_stack(include_transcript: bool = True):
    transcript = SimpleNamespace(
        full_text="hello world",
        segments=[
            SimpleNamespace(text="hello", start=0.0, end=0.5),
            SimpleNamespace(text="world", start=0.6, end=1.0),
        ],
        model_name="base",
        vowel_formants=[],
        to_dict=lambda: {
            "full_text": "hello world",
            "segments": [
                {"text": "hello", "start": 0.0, "end": 0.5},
                {"text": "world", "start": 0.6, "end": 1.0},
            ],
            "model_name": "base",
            "vowel_formants": [],
        },
    )

    insights = [
        SimpleNamespace(
            metric_name="Pitch",
            value=205.0,
            classification="feminine",
            explanation="Pitch sits in the feminine range.",
            suggestion="Keep this stability.",
        )
    ]

    patches = [
        patch("vocal_analyzer.web.api.load_audio", return_value=object()),
        patch("vocal_analyzer.web.api.analyze_sound", return_value=_FakeAnalysisResult()),
        patch("vocal_analyzer.web.api.extract_timeline", return_value=_FakeTimeline()),
        patch("vocal_analyzer.web.api.interpret_result", return_value=insights),
        patch("vocal_analyzer.web.api.generate_summary", return_value="Looks good."),
    ]
    if include_transcript:
        patches.extend(
            [
                patch(
                    "vocal_analyzer.engine.transcription.transcribe_audio",
                    return_value=transcript,
                ),
                patch(
                    "vocal_analyzer.engine.vowel_formants.extract_segment_formants",
                    return_value=[],
                ),
            ]
        )
    return patches


def test_upload_no_file(client):
    """Upload with no file should return 422 (validation error)."""
    resp = client.post("/api/upload")
    assert resp.status_code == 422


def test_status_unknown_job(client):
    """Querying a non-existent job should return 404."""
    resp = client.get("/api/status/nonexistent")
    assert resp.status_code == 404
    assert resp.json()["error"] == "Job not found"


def test_result_unknown_job(client):
    """Querying results for a non-existent job should return 404."""
    resp = client.get("/api/result/nonexistent")
    assert resp.status_code == 404


def test_audio_unknown_job(client):
    """Requesting audio for a non-existent job should return 404."""
    resp = client.get("/api/audio/nonexistent")
    assert resp.status_code == 404


def test_sessions_endpoint(client):
    """Sessions endpoint should return saved sessions."""
    sessions = [
        SimpleNamespace(
            id="session-1",
            label="Morning",
            timestamp="2026-04-02T10:00:00Z",
            result=SimpleNamespace(audio_info=SimpleNamespace(file_path="voice.wav")),
        )
    ]

    with patch(
        "vocal_analyzer.storage.json_storage.JsonStorage.list_sessions",
        return_value=sessions,
    ):
        resp = client.get("/api/sessions")

    assert resp.status_code == 200
    assert resp.json() == [
        {
            "id": "session-1",
            "label": "Morning",
            "timestamp": "2026-04-02T10:00:00Z",
            "filename": "voice.wav",
        }
    ]


def test_static_index(client):
    """The index.html should be served at root."""
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Vocal Analyzer" in resp.text


def test_upload_happy_path_returns_completed_result(client):
    """Uploading audio should synchronously produce a completed result in tests."""
    with (
        _patch_analysis_stack()[0],
        _patch_analysis_stack()[1],
        _patch_analysis_stack()[2],
        _patch_analysis_stack()[3],
        _patch_analysis_stack()[4],
        _patch_analysis_stack()[5],
        _patch_analysis_stack()[6],
    ):
        resp = client.post(
            "/api/upload",
            files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
        )

    assert resp.status_code == 200
    job_id = resp.json()["job_id"]

    status_resp = client.get(f"/api/status/{job_id}")
    assert status_resp.status_code == 200
    assert status_resp.json()["status"] == "done"
    assert status_resp.json()["filename"] == "voice.wav"

    result_resp = client.get(f"/api/result/{job_id}")
    assert result_resp.status_code == 200
    payload = result_resp.json()
    assert set(payload["ranges"]) == {"pitch", "pitch_variability", "f1", "f2", "f3", "hnr"}
    assert payload["summary"] == "Looks good."
    assert payload["transcript"]["full_text"] == "hello world"
    assert payload["timeline"]["word_segments"] == [
        {"text": "hello", "start": 0.0, "end": 0.5},
        {"text": "world", "start": 0.6, "end": 1.0},
    ]


def test_upload_sanitizes_filename(client):
    """Multipart filenames should be reduced to a safe basename."""
    with (
        _patch_analysis_stack(include_transcript=False)[0],
        _patch_analysis_stack(include_transcript=False)[1],
        _patch_analysis_stack(include_transcript=False)[2],
        _patch_analysis_stack(include_transcript=False)[3],
        _patch_analysis_stack(include_transcript=False)[4],
    ):
        resp = client.post(
            "/api/upload",
            files={"file": ("../../evil.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
        )

    job_id = resp.json()["job_id"]
    status_resp = client.get(f"/api/status/{job_id}")
    assert status_resp.json()["filename"] == "evil.wav"

    with api._jobs_lock:
        audio_path = api._jobs[job_id]["audio_path"]
    assert audio_path.startswith(str(api._upload_dir))
    assert ".." not in audio_path


def test_upload_rejects_oversized_files(client, monkeypatch):
    """Uploads larger than the configured limit should return 413."""
    monkeypatch.setattr(api, "UPLOAD_SIZE_LIMIT_BYTES", 4)

    resp = client.post(
        "/api/upload",
        files={"file": ("voice.wav", BytesIO(b"12345"), "audio/wav")},
    )

    assert resp.status_code == 413
    assert "500 MB limit" in resp.json()["error"]
    assert not any(api._upload_dir.iterdir())


def test_audio_endpoint_uses_guessed_mime_type(client):
    """Audio playback should preserve a more specific content type than audio/wav."""
    with (
        _patch_analysis_stack(include_transcript=False)[0],
        _patch_analysis_stack(include_transcript=False)[1],
        _patch_analysis_stack(include_transcript=False)[2],
        _patch_analysis_stack(include_transcript=False)[3],
        _patch_analysis_stack(include_transcript=False)[4],
    ):
        upload_resp = client.post(
            "/api/upload",
            files={"file": ("voice.mp3", BytesIO(b"fake-mp3"), "audio/mpeg")},
        )

    job_id = upload_resp.json()["job_id"]
    audio_resp = client.get(f"/api/audio/{job_id}")

    assert audio_resp.status_code == 200
    assert audio_resp.headers["content-type"].startswith("audio/mpeg")
