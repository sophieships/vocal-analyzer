"""The installed server stamps each stored report with the input hash (ADR 0004).

The FLAC case uses the ``cmu_slt_flac`` fixture, which encodes
``spikes/fixtures/cmu-slt-a0001.wav`` with ``scripts/encode_flac_fixture.py``.
"""

import hashlib
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path

import pytest

from tests.helpers.web_api import _enter_analysis_patches, _run_inline_allow_error
from vocal_analyzer.web import analysis_runtime

REPO = Path(__file__).resolve().parents[2]
WAV = REPO / "spikes/fixtures/cmu-slt-a0001.wav"


def _stored_provenance(job_id: str) -> dict:
    job = analysis_runtime._get_job_store().get(job_id)
    assert job is not None and job.status == "done", job
    return job.result["provenance"]


def _upload(client, path: Path, content_type: str, **data: str) -> str:
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        response = client.post(
            "/api/v1/jobs",
            files={"file": (path.name, BytesIO(path.read_bytes()), content_type)},
            data=data or None,
        )
    assert response.status_code == 200, response.text
    return response.json()["job_id"]


@pytest.mark.parametrize(
    ("audio", "content_type"), [("wav", "audio/wav"), ("flac", "audio/flac")], ids=["wav", "flac"]
)
def test_upload_records_the_hash_of_the_uploaded_bytes(client, cmu_slt_flac, audio, content_type):
    path = WAV if audio == "wav" else cmu_slt_flac
    expected = hashlib.sha256(path.read_bytes()).hexdigest()

    job_id = _upload(client, path, content_type)

    provenance = _stored_provenance(job_id)
    assert provenance["input_sha256"] == expected
    # The installed app decodes the uploaded file itself; nothing converted is stored.
    assert provenance["stored_sha256"] is None
    assert provenance["runtime"]["kind"] == "installed"
    assert set(provenance) == {
        "method_versions",
        "analysis_settings",
        "input_sha256",
        "stored_sha256",
        "runtime",
        "profile",
    }
    session = client.get(f"/api/v1/sessions/{job_id}").json()
    assert session["result"]["provenance"]["input_sha256"] == expected


def test_held_take_records_the_hash_when_it_is_analysed(client):
    expected = hashlib.sha256(WAV.read_bytes()).hexdigest()
    job_id = _upload(
        client, WAV, "audio/wav", mode="hold", record_id="7a1c2e3d-4b5f-4a6e-8c9d-0e1f2a3b4c5d"
    )

    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        response = client.post(f"/api/v1/jobs/{job_id}/analyze")
    assert response.status_code == 202, response.text

    assert _stored_provenance(job_id)["input_sha256"] == expected


def test_rerun_keeps_the_original_hash_and_names_the_original(client, cmu_slt_flac):
    expected = hashlib.sha256(cmu_slt_flac.read_bytes()).hexdigest()
    original = _upload(client, cmu_slt_flac, "audio/flac")

    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        response = client.post(f"/api/v1/sessions/{original}/jobs")
    assert response.status_code == 200, response.text
    rerun = response.json()["job_id"]

    provenance = _stored_provenance(rerun)
    assert provenance["input_sha256"] == expected
    assert provenance["rerun_of"] == original


def _fail_rerun(client, monkeypatch, original: str) -> str:
    monkeypatch.setattr(analysis_runtime._executor, "submit", _run_inline_allow_error)
    with ExitStack() as stack:
        _enter_analysis_patches(stack, load_audio_side_effect=RuntimeError("decoder crashed"))
        response = client.post(f"/api/v1/sessions/{original}/jobs")
    assert response.status_code == 200, response.text
    rerun = response.json()["job_id"]
    job = analysis_runtime._get_job_store().get(rerun)
    assert job is not None and job.status == "error", job
    return rerun


def _retry(client, job_id: str) -> None:
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        response = client.post(f"/api/v1/jobs/{job_id}/analyze")
    assert response.status_code == 202, response.text


def test_retried_rerun_keeps_the_original_hash_and_names_the_original(
    client, monkeypatch, cmu_slt_flac
):
    expected = hashlib.sha256(cmu_slt_flac.read_bytes()).hexdigest()
    original = _upload(client, cmu_slt_flac, "audio/flac")
    rerun = _fail_rerun(client, monkeypatch, original)

    _retry(client, rerun)

    provenance = _stored_provenance(rerun)
    assert provenance["input_sha256"] == expected
    assert provenance["rerun_of"] == original


def test_retried_rerun_of_a_session_saved_without_a_hash_keeps_the_null_hash(client, monkeypatch):
    original = _upload(client, WAV, "audio/wav")
    store = analysis_runtime._get_job_store()
    saved = store.get(original)
    assert saved is not None and saved.result is not None
    # A session saved before reports carried a provenance block (#1033).
    store.update(original, result={k: v for k, v in saved.result.items() if k != "provenance"})
    rerun = _fail_rerun(client, monkeypatch, original)

    _retry(client, rerun)

    provenance = _stored_provenance(rerun)
    assert provenance["input_sha256"] is None
    assert provenance["rerun_of"] == original


def test_upload_records_a_fixed_formant_ceiling_and_no_preprocessing(client):
    job_id = _upload(client, WAV, "audio/wav", max_formant_hz="5000", preprocess="false")

    settings = _stored_provenance(job_id)["analysis_settings"]
    assert settings["max_formant_hz"] == 5000.0
    assert settings["preprocess"] is False


def test_held_take_analyses_with_the_ceiling_and_preprocessing_it_was_held_with(client):
    job_id = _upload(
        client, WAV, "audio/wav", mode="hold", record_id="7a1c2e3d-4b5f-4a6e-8c9d-0e1f2a3b4c5d",
        max_formant_hz="5000", preprocess="false",
    )
    with ExitStack() as stack:
        _enter_analysis_patches(stack)
        response = client.post(f"/api/v1/jobs/{job_id}/analyze")
    assert response.status_code == 202, response.text

    settings = _stored_provenance(job_id)["analysis_settings"]
    assert settings["max_formant_hz"] == 5000.0
    assert settings["preprocess"] is False


@pytest.mark.parametrize("ceiling", ["0", "-5000", "8000.5", "1e9", "inf", "nan"])
def test_upload_refuses_a_formant_ceiling_that_is_not_positive_and_finite_up_to_nyquist(
    client, ceiling
):
    response = client.post(
        "/api/v1/jobs",
        files={"file": (WAV.name, BytesIO(WAV.read_bytes()), "audio/wav")},
        data={"max_formant_hz": ceiling},
    )

    assert response.status_code == 422, response.text
    assert response.json()["code"] == "validation_failed"
