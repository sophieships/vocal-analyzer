"""Recovering an analysis job for the same take: reuse, repair and fencing."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest

from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web import analysis_runtime


def test_recovered_upload_preserves_label_identity_and_reuses_job(client, monkeypatch):
    calls = []
    monkeypatch.setattr(
        analysis_runtime._executor, "submit", lambda *args, **kwargs: calls.append(args[1])
    )
    for _ in range(2):
        response = client.post(
            "/api/v1/jobs",
            files={"file": ("take.wav", b"audio", "audio/wav")},
            data={"record_id": "4ec0e4ed-0000-4000-8000-000000000001", "label": "Recovered label"},
        )
        assert response.status_code == 200
    store = analysis_runtime._get_job_store()
    job = store.get(response.json()["job_id"])
    assert job.input["record_id"] == "4ec0e4ed-0000-4000-8000-000000000001"
    assert job.label == "Recovered label"
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("label", "stored"), [("  " + "x" * 5000 + " ", "x" * 120), ("   ", None)]
)
def test_upload_label_is_trimmed_and_cut_like_a_live_take_label(
    client, monkeypatch, label, stored
):
    monkeypatch.setattr(analysis_runtime._executor, "submit", lambda *args, **kwargs: None)
    response = client.post(
        "/api/v1/jobs",
        files={"file": ("take.wav", b"audio", "audio/wav")},
        data={"mode": "hold", "record_id": "10a6e1ab-0000-4000-8000-000000000001", "label": label},
    )
    assert response.status_code == 200
    assert analysis_runtime._get_job_store().get(response.json()["job_id"]).label == stored


def test_finalization_retry_repairs_crash_before_audio_copy(client, tmp_path, monkeypatch):
    source = tmp_path / "take.wav"
    source.write_bytes(b"durable recording")
    calls = []
    monkeypatch.setattr(
        analysis_runtime._executor, "submit", lambda *args, **kwargs: calls.append(args[1])
    )
    copy = analysis_runtime.shutil.copy2

    def crash(*args):
        raise KeyboardInterrupt("crash before audio copy")

    monkeypatch.setattr(analysis_runtime.shutil, "copy2", crash)
    with pytest.raises(KeyboardInterrupt):
        analysis_runtime.submit_analysis_job_from_audio(
            source, filename="take.wav", record_id="crashed"
        )
    monkeypatch.setattr(analysis_runtime.shutil, "copy2", copy)
    job_id = analysis_runtime.submit_analysis_job_from_audio(
        source, filename="take.wav", record_id="crashed"
    )
    store = analysis_runtime._get_job_store()
    job = store.get(job_id)
    assert store.resolve_audio_path(job_id, job.audio_path).read_bytes() == b"durable recording"
    assert len(calls) == 1
    store.advance(
        job_id, expect=("queued", job.attempt), to="error", error={"code": "audio_not_found"}
    )
    analysis_runtime.submit_analysis_job_from_audio(
        source, filename="take.wav", record_id="crashed"
    )
    assert store.get(job_id).status == "queued"
    assert len(calls) == 2


def test_finalization_repair_fences_original_executor(client, tmp_path, monkeypatch):
    submissions = []
    monkeypatch.setattr(
        analysis_runtime._executor,
        "submit",
        lambda *args, **kwargs: submissions.append(kwargs["attempt"]),
    )
    source = tmp_path / "source.wav"
    source.write_bytes(b"retained recording")
    store = analysis_runtime._get_job_store()
    job_id = analysis_runtime.submit_analysis_job_from_audio(
        source, filename="take.wav", record_id="running-repair"
    )
    store.resolve_audio_path(job_id, store.get(job_id).audio_path).unlink()
    analysis_runtime.submit_analysis_job_from_audio(
        source, filename="take.wav", record_id="running-repair"
    )
    assert len(store.list()[0]) == 1
    assert submissions[0] == 1
    assert len(submissions) == 2
    assert not analysis_runtime._update_job(
        job_id, expect=("queued", 1), to="queued", message="obsolete result"
    )
    assert analysis_runtime._update_job(
        job_id, expect=("queued", submissions[1]), to="queued", message="current result"
    )
    assert store.get(job_id).message == "current result"
    assert store.resolve_audio_path(job_id, store.get(job_id).audio_path).read_bytes() == (
        b"retained recording"
    )


def test_finalization_reuses_take_identity_after_lost_response(tmp_path, monkeypatch):
    store = JobStore(tmp_path / "jobs")
    monkeypatch.setattr(analysis_runtime, "_job_store", store)
    audio = tmp_path / "take.wav"
    audio.write_bytes(b"recorded audio")

    def finalize():
        return analysis_runtime.submit_analysis_job_from_audio(
            audio, filename="take.wav", hold=True, label="Practice label", record_id="retry-take"
        )

    with ThreadPoolExecutor(max_workers=3) as pool:
        ids = list(pool.map(lambda _: finalize(), range(3)))
    assert len(set(ids)) == 1
    job = store.get(ids[0])
    assert job.input["record_id"] == "retry-take"
    assert job.label == "Practice label"
    assert store.resolve_audio_path(job.id, job.audio_path).read_bytes() == b"recorded audio"


@pytest.mark.parametrize(
    "record_id", ["0123456789ab", "4EC0E4ED-0000-4000-8000-000000000001", "x" * 36]
)
def test_an_upload_with_a_record_id_other_than_a_lowercase_uuid_is_refused(
    client, monkeypatch, record_id
):
    monkeypatch.setattr(analysis_runtime._executor, "submit", lambda *args, **kwargs: None)

    response = client.post(
        "/api/v1/jobs",
        files={"file": ("take.wav", b"audio", "audio/wav")},
        data={"mode": "hold", "record_id": record_id},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "validation_failed"
    assert analysis_runtime._get_job_store().list() == ([], None)
