"""Golden parsed-JSON shapes for routes gaining response models in #398.

These literals pin the wire contract, including deliberate additive fields for
resolved analysis settings and persisted Practice scoring. Unintended added,
omitted, or renamed keys must fail even if the schema looks plausible.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vocal_analyzer.cli.config import UserConfig
from vocal_analyzer.storage.enrollments import Enrollment
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web import analysis_runtime, api, references_api
from vocal_analyzer.web.app import create_app
from vocal_analyzer.web.practice_records import PracticeRecord


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(analysis_runtime, "_job_store", JobStore(tmp_path / "jobs"))
    monkeypatch.setattr(analysis_runtime, "_upload_dir", tmp_path / "uploads")
    analysis_runtime._upload_dir.mkdir()
    with TestClient(create_app()) as test_client:
        yield test_client


def _enrollment() -> Enrollment:
    return Enrollment(
        name="baseline",
        embedding=(0.1, 0.2),
        embedding_model_name="wespeaker",
        embedding_model_version="v1",
        source_path="/tmp/reference.wav",
        source_sha256="abc123",
        created_at="2026-07-11T12:00:00+00:00",
    )


def _practice_record() -> PracticeRecord:
    return PracticeRecord(
        id="practice-1",
        timestamp="2026-07-11T13:00:00+00:00",
        duration_seconds=12.5,
        percent_in_target=72.0,
        exercise=None,
        median_pitch_hz=None,
        median_dispersion_hz=None,
        target_low=None,
        target_high=None,
        session_id=None,
        self_rating=None,
        feedback_mode=None,
        stage_kind=None,
        plan_id=None,
    )


CONFIG_BODY = {
    "whisper_model": "small",
    "whisper_backend": "mlx",
    "supported_models": ["tiny", "base", "small", "medium"],
    "supported_backends": ["auto", "faster-whisper", "mlx"],
    "goal_profile": "androgynous_reference",
    "show_classification": False,
    "capabilities": {"transcription": {"mlx": True}},
    "analysis_settings": {
        "pitch_floor": 75.0,
        "pitch_ceiling": 600.0,
        "formant_mode": "both",
        "adaptive_pitch": True,
        "optimize_formant_ceiling": True,
        "goal_profile": "androgynous_reference",
        "sibilant_method": "energy",
        "speaker_similarity_method": "off",
        "speaker_reference": None,
        "model": "small",
        "backend": "mlx",
        "alignment_backend": "transcript",
        "alignment_language": "en",
    },
}


def test_config_get_and_put_exact_response_shapes(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = UserConfig(
        whisper_model="small",
        whisper_backend="mlx",
        goal_profile="androgynous_reference",
        show_classification=False,
    )
    monkeypatch.setattr(api, "load_config", lambda: config)
    monkeypatch.setattr(api, "persist_config_update", lambda **_kwargs: config)
    monkeypatch.setattr(api, "capabilities", lambda: {"transcription": {"mlx": True}})

    assert client.get("/api/v1/config").json() == CONFIG_BODY
    response = client.put(
        "/api/v1/config",
        json={"whisper_model": "small", "whisper_backend": "mlx"},
    )
    assert response.json() == CONFIG_BODY


REFERENCE_BODY = {
    "name": "baseline",
    "embedding_model_name": "wespeaker",
    "embedding_model_version": "v1",
    "created_at": "2026-07-11T12:00:00+00:00",
}


def test_reference_get_alias_and_post_exact_response_shapes(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    enrollment = _enrollment()
    monkeypatch.setattr(references_api, "list_enrollments", lambda: [enrollment])

    expected_list = {"references": [REFERENCE_BODY]}
    assert client.get("/api/v1/references").json() == expected_list
    assert client.get("/api/v1/speaker-references").json() == expected_list

    monkeypatch.setattr(references_api, "list_enrollments", lambda: [])
    monkeypatch.setattr(references_api, "enroll_from_audio", lambda *_a, **_k: enrollment)
    response = client.post(
        "/api/v1/references",
        files={"file": ("reference.wav", b"RIFF....WAVE", "audio/wav")},
        data={"name": "baseline"},
    )
    assert response.status_code == 201
    assert response.json() == REFERENCE_BODY


PROFILES_BODY = {
    "profiles": [
        {
            "key": "feminine_reference",
            "display_name": "Feminine reference",
            "description": "Overlay targets for pitch, resonance, and expressiveness. "
            "Default profile; preserves the historical interpretation.",
            "target_labels": {
                "pitch": "feminine",
                "resonance": "feminine",
                "expressiveness": "feminine",
            },
            "classify_metrics": ["pitch", "resonance"],
            "target_bands": {
                "pitch": {"low": 165, "high": 255},
                "resonance": {"low": 1175, "high": 1300},
                "expressiveness": {"low": 3.0, "high": 6.0},
            },
            "target_directions": {
                "pitch": "up",
                "resonance": "up",
                "expressiveness": "center",
            },
        },
        {
            "key": "masculine_reference",
            "display_name": "Masculine reference",
            "description": "Overlay targets for pitch, resonance, and expressiveness.",
            "target_labels": {
                "pitch": "masculine",
                "resonance": "masculine",
                "expressiveness": "masculine",
            },
            "classify_metrics": ["pitch", "resonance"],
            "target_bands": {
                "pitch": {"low": 90, "high": 155},
                "resonance": {"low": 990, "high": 1100},
                "expressiveness": {"low": 3.0, "high": 6.0},
            },
            "target_directions": {
                "pitch": "down",
                "resonance": "down",
                "expressiveness": "center",
            },
        },
        {
            "key": "androgynous_reference",
            "display_name": "Androgynous reference",
            "description": "Overlay targets for pitch, resonance, and expressiveness.",
            "target_labels": {
                "pitch": "androgynous",
                "resonance": "androgynous",
                "expressiveness": "androgynous",
            },
            "classify_metrics": ["pitch", "resonance"],
            "target_bands": {
                "pitch": {"low": 155, "high": 165},
                "resonance": {"low": 1100, "high": 1175},
                "expressiveness": {"low": 3.0, "high": 6.0},
            },
            "target_directions": {
                "pitch": "center",
                "resonance": "center",
                "expressiveness": "center",
            },
        },
        {
            "key": "custom_tracking_only",
            "display_name": "Tracking only (no target)",
            "description": "Render raw measurements with no reference band overlay. "
            "Use this profile to track changes over time without committing to a target.",
            "target_labels": {},
            "classify_metrics": [],
            "target_bands": {},
            "target_directions": {},
        },
    ],
    "default_profile": "feminine_reference",
}


def test_profiles_exact_response_shape(client: TestClient) -> None:
    assert client.get("/api/v1/profiles").json() == PROFILES_BODY


PRACTICE_BODY = {
    "id": "practice-1",
    "timestamp": "2026-07-11T13:00:00+00:00",
    "duration_seconds": 12.5,
    "percent_in_target": 72.0,
    "exercise": None,
    "exercise_id": None,
    "exercise_adherence": None,
    "dispersion_estimator": None,
    "retention_dropped_count": 0,
    "median_pitch_hz": None,
    "median_dispersion_hz": None,
    "target_low": None,
    "target_high": None,
    "session_id": None,
    "self_rating": None,
    "feedback_mode": None,
    "stage_kind": None,
    "plan_id": None,
}


def test_practice_get_and_post_exact_response_shapes(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = _practice_record()
    monkeypatch.setattr(api, "load_practice_records", lambda: [record])
    monkeypatch.setattr(api, "append_practice_record", lambda **_kwargs: record)

    assert client.get("/api/v1/practice-records").json() == {"items": [PRACTICE_BODY]}
    response = client.post(
        "/api/v1/practice-records",
        json={
            "duration_seconds": 12.5,
            "percent_in_target": 72.0,
            "target_low": 145.0,
            "target_high": 175.0,
        },
    )
    assert response.status_code == 201
    assert response.json() == PRACTICE_BODY
