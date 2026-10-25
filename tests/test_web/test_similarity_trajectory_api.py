"""GET /api/v1/sessions/similarity-trajectory."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import patch

import numpy as np
import parselmouth

from tests.helpers.web_api import (
    _WESPEAKER_ARTIFACT_SHA256,
    _WESPEAKER_PREPROCESSING_ID,
    _seed_job,
)
from vocal_analyzer.storage.enrollments import Enrollment
from vocal_analyzer.storage.session_embeddings import SessionEmbedding, save_session_embedding
from vocal_analyzer.web import analysis_runtime, session_embedding_sidecar, similarity_trajectory


def _sidecar(
    vector: tuple[float, ...],
    *,
    artifact_sha256: str | None = _WESPEAKER_ARTIFACT_SHA256,
    preprocessing_id: str | None = _WESPEAKER_PREPROCESSING_ID,
) -> SessionEmbedding:
    return SessionEmbedding(
        vector,
        "wespeaker_voxceleb_resnet34",
        "LM",
        artifact_sha256=artifact_sha256,
        preprocessing_id=preprocessing_id,
    )


def _seed_trajectory(rows: tuple[tuple[str, int, SessionEmbedding | None], ...]) -> None:
    store = analysis_runtime._get_job_store()
    for job_id, day, sidecar in rows:
        _seed_job(
            job_id,
            status="done",
            filename=f"{job_id}.wav",
            result={"analysis": {}},
            last_heartbeat=datetime(2026, 4, day, 10, tzinfo=UTC).timestamp(),
        )
        if sidecar is not None:
            save_session_embedding(store.session_embedding_path(job_id), sidecar)


def test_similarity_trajectory_uses_earliest_compatible_private_embedding(client):
    _seed_trajectory(
        (
            ("take-1", 1, _sidecar((1.0, 0.0))),
            # take-2 has no sidecar (optional-extra case).
            ("take-2", 2, None),
            # A schema-1 sidecar with the same name and version is legacy.
            ("take-3", 3, _sidecar((1.0, 0.0), artifact_sha256=None, preprocessing_id=None)),
            ("take-4", 4, _sidecar((0.8, 0.6))),
        )
    )

    response = client.get("/api/v1/sessions/similarity-trajectory")

    assert response.status_code == 200
    payload = response.json()
    assert payload["reference"] == {
        "kind": "earliest_session",
        "id": "take-1",
        "label": "take-1.wav",
        "created_at": "2026-04-01T10:00:00+00:00",
        "embedding_model_name": "wespeaker_voxceleb_resnet34",
        "embedding_model_version": "LM",
    }
    assert payload["points"] == [
        {
            "session_id": "take-1",
            "label": "take-1.wav",
            "timestamp": "2026-04-01T10:00:00+00:00",
            "similarity": 1.0,
        },
        {
            "session_id": "take-4",
            "label": "take-4.wav",
            "timestamp": "2026-04-04T10:00:00+00:00",
            "similarity": 0.8,
        },
    ]
    assert payload["unavailable_session_count"] == 2
    assert '"embedding":' not in response.text


def test_similarity_trajectory_excludes_other_artifact_and_preprocessing_cohorts(client):
    _seed_trajectory(
        (
            ("other-artifact", 1, _sidecar((1.0, 0.0), artifact_sha256="c" * 64)),
            ("other-recipe", 2, _sidecar((1.0, 0.0), preprocessing_id="d" * 64)),
            ("current-first", 3, _sidecar((0.6, 0.8))),
            ("current-latest", 4, _sidecar((0.0, 1.0))),
        )
    )

    payload = client.get("/api/v1/sessions/similarity-trajectory").json()

    assert payload["reference"]["id"] == "current-first"
    assert [(point["session_id"], point["similarity"]) for point in payload["points"]] == [
        ("current-first", 1.0),
        ("current-latest", 0.8),
    ]
    assert payload["unavailable_session_count"] == 2


def test_similarity_trajectory_with_only_legacy_sidecars_has_no_reference(client):
    _seed_trajectory(
        (("legacy", 1, _sidecar((1.0, 0.0), artifact_sha256=None, preprocessing_id=None)),)
    )

    payload = client.get("/api/v1/sessions/similarity-trajectory").json()

    assert payload == {"reference": None, "points": [], "unavailable_session_count": 1}


def _target_enrollment(**identity: str) -> Enrollment:
    return Enrollment(
        name="target",
        embedding=(0.0, 1.0),
        embedding_model_name="wespeaker_voxceleb_resnet34",
        embedding_model_version="LM",
        source_path="/a.wav",
        source_sha256="sha",
        created_at="2026-03-01T10:00:00+00:00",
        **identity,
    )


def test_similarity_trajectory_can_use_named_speaker_reference(client, monkeypatch):
    _seed_trajectory((("named-trajectory", 2, _sidecar((0.8, 0.6))),))
    monkeypatch.setattr(
        similarity_trajectory,
        "load_enrollment",
        lambda _name: _target_enrollment(
            artifact_sha256=_WESPEAKER_ARTIFACT_SHA256,
            preprocessing_id=_WESPEAKER_PREPROCESSING_ID,
        ),
    )

    payload = client.get(
        "/api/v1/sessions/similarity-trajectory?reference=target"
    ).json()

    assert payload["reference"]["kind"] == "speaker_reference"
    assert payload["reference"]["id"] == "target"
    assert payload["points"][0]["similarity"] == 0.6


def test_similarity_trajectory_rejects_a_legacy_named_reference(client, monkeypatch):
    _seed_trajectory((("named-trajectory", 2, _sidecar((0.8, 0.6))),))
    monkeypatch.setattr(
        similarity_trajectory, "load_enrollment", lambda _name: _target_enrollment()
    )

    response = client.get("/api/v1/sessions/similarity-trajectory?reference=target")

    assert response.status_code == 409
    assert response.json()["code"] == "embedding_model_mismatch"


def test_similarity_trajectory_gracefully_reports_missing_embeddings(client):
    _seed_job(
        "legacy-session",
        status="done",
        result={"analysis": {}},
    )

    response = client.get("/api/v1/sessions/similarity-trajectory")

    assert response.status_code == 200
    assert response.json() == {
        "reference": None,
        "points": [],
        "unavailable_session_count": 1,
    }


def test_similarity_trajectory_rejects_invalid_or_missing_named_reference(
    client, monkeypatch
):
    invalid = client.get(
        "/api/v1/sessions/similarity-trajectory?reference=Bad%20Name!"
    )
    assert invalid.status_code == 422
    assert invalid.json()["code"] == "invalid_name"

    monkeypatch.setattr(
        similarity_trajectory,
        "load_enrollment",
        lambda _name: (_ for _ in ()).throw(
            similarity_trajectory.EnrollmentNotFoundError("missing")
        ),
    )
    missing = client.get(
        "/api/v1/sessions/similarity-trajectory?reference=missing"
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "reference_not_found"


def test_similarity_trajectory_recomputes_a_vector_whose_save_failed(client):
    _seed_trajectory((("take-1", 1, _sidecar((1.0, 0.0))), ("take-2", 2, None)))
    store = analysis_runtime._get_job_store()
    store.update(
        "take-2",
        speaker_vector_error={"code": "speaker_vector_save_failed", "message": "disk full"},
    )
    sound = parselmouth.Sound(np.zeros(16_000), sampling_frequency=16_000)
    embedding = (np.array([0.6, 0.8]), "wespeaker_voxceleb_resnet34", "LM")

    with (
        patch.object(session_embedding_sidecar, "load_audio", return_value=sound),
        patch.object(
            session_embedding_sidecar,
            "try_compute_speaker_embedding",
            return_value=(embedding, None),
        ),
    ):
        response = client.get("/api/v1/sessions/similarity-trajectory")

    body = response.json()
    assert [(point["session_id"], round(point["similarity"], 6)) for point in body["points"]] == [
        ("take-1", 1.0),
        ("take-2", 0.6),
    ]
    assert body["unavailable_session_count"] == 0
    assert store.session_embedding_path("take-2").exists()
    assert client.get("/api/v1/jobs/take-2").json()["speaker_vector_error"] is None


def test_similarity_trajectory_counts_a_failed_vector_it_cannot_recompute(client):
    _seed_trajectory((("take-1", 1, _sidecar((1.0, 0.0))), ("take-2", 2, None)))
    analysis_runtime._get_job_store().update(
        "take-2",
        speaker_vector_error={"code": "speaker_vector_save_failed", "message": "disk full"},
    )
    sound = parselmouth.Sound(np.zeros(16_000), sampling_frequency=16_000)

    with (
        patch.object(session_embedding_sidecar, "load_audio", return_value=sound),
        patch.object(
            session_embedding_sidecar,
            "try_compute_speaker_embedding",
            return_value=(None, "model_not_downloaded"),
        ),
    ):
        body = client.get("/api/v1/sessions/similarity-trajectory").json()

    assert [point["session_id"] for point in body["points"]] == ["take-1"]
    assert body["unavailable_session_count"] == 1
    assert client.get("/api/v1/jobs/take-2").json()["speaker_vector_error"] == {
        "code": "speaker_vector_save_failed",
        "message": "disk full",
    }
