"""A completed analysis's private speaker vector and what happens when it cannot be saved."""

from __future__ import annotations

import sqlite3
from contextlib import ExitStack
from unittest.mock import patch

import numpy as np
import pytest

from tests.helpers.web_api import (
    _WESPEAKER_ARTIFACT_SHA256,
    _WESPEAKER_PREPROCESSING_ID,
    WEB_RUNTIME,
    _enter_analysis_patches,
    _upload,
)
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.storage.session_embeddings import load_session_embedding
from vocal_analyzer.web import analysis_runtime


def test_upload_persists_private_session_embedding(client):
    vector = np.array([0.6, 0.8], dtype=np.float32)

    with ExitStack() as stack:
        _enter_analysis_patches(stack, include_transcript=False)
        stack.enter_context(
            patch(
                f"{WEB_RUNTIME}.try_compute_speaker_embedding",
                return_value=((vector, "wespeaker_voxceleb_resnet34", "LM"), None),
            )
        )
        resp = _upload(client)

    job_id = resp.json()["job_id"]
    sidecar = analysis_runtime._get_job_store().session_embedding_path(job_id)
    stored = load_session_embedding(sidecar)

    assert resp.status_code == 200
    assert stored.embedding == pytest.approx((0.6, 0.8))
    assert stored.model_name == "wespeaker_voxceleb_resnet34"
    assert stored.artifact_sha256 == _WESPEAKER_ARTIFACT_SHA256
    assert stored.preprocessing_id == _WESPEAKER_PREPROCESSING_ID
    # Sensitive vectors stay out of both public payloads.
    assert "speaker_embedding" not in client.get(f"/api/v1/jobs/{job_id}").text
    assert "speaker_embedding" not in client.get(f"/api/v1/sessions/{job_id}").text


def test_session_embedding_write_failure_completes_the_job_and_records_it(client):
    vector = np.array([0.6, 0.8], dtype=np.float32)
    with ExitStack() as stack:
        _enter_analysis_patches(stack, include_transcript=False)
        stack.enter_context(
            patch(
                f"{WEB_RUNTIME}.try_compute_speaker_embedding",
                return_value=((vector, "wespeaker_voxceleb_resnet34", "LM"), None),
            )
        )
        stack.enter_context(
            patch(
                "vocal_analyzer.storage.job_storage.save_session_embedding",
                side_effect=OSError("disk full"),
            )
        )
        resp = _upload(client)

    job_id = resp.json()["job_id"]
    payload = client.get(f"/api/v1/jobs/{job_id}").json()
    assert payload["status"] == "done"
    assert payload["error"] is None
    assert payload["speaker_vector_error"] == {
        "code": "speaker_vector_save_failed",
        "message": "The speaker vector could not be saved (OSError).",
    }
    assert not analysis_runtime._get_job_store().session_embedding_path(job_id).exists()


def test_session_embedding_attempt_check_failure_does_not_fail_analysis(client):
    vector = np.array([0.6, 0.8], dtype=np.float32)
    with ExitStack() as stack:
        _enter_analysis_patches(stack, include_transcript=False)
        stack.enter_context(
            patch(
                f"{WEB_RUNTIME}.try_compute_speaker_embedding",
                return_value=((vector, "wespeaker_voxceleb_resnet34", "LM"), None),
            )
        )
        stack.enter_context(
            patch.object(
                JobStore,
                "attempt_is_current",
                side_effect=sqlite3.OperationalError("database is locked"),
            )
        )
        resp = _upload(client)

    job = analysis_runtime._get_job_store().get(resp.json()["job_id"])
    assert resp.status_code == 200
    assert job is not None
    assert job.status == "done"
