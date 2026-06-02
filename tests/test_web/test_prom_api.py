from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.test_web.test_api import _FakeAnalysisResult
from vocal_analyzer.storage.jobs import Job, JobStore
from vocal_analyzer.storage.prom import PromStore
from vocal_analyzer.web import api as web_api
from vocal_analyzer.web import prom_api
from vocal_analyzer.web.app import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(web_api, "_job_store", JobStore(tmp_path / "jobs"))
    monkeypatch.setattr(prom_api, "_prom_store", PromStore(tmp_path / "prom"))
    with TestClient(create_app()) as test_client:
        yield test_client


def _seed_done_job(
    *,
    job_id: str,
    created_at: str,
    pitch_median: float,
) -> None:
    result = _FakeAnalysisResult()
    result._result.pitch.median = pitch_median
    result._result.pitch.mean = pitch_median
    path = web_api._get_job_store().artifact_path(job_id, "voice.wav")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"RIFF")
    job = Job.new(
        id=job_id,
        input={},
        audio_path=str(path),
        filename="voice.wav",
    )
    job = job.with_updates(
        status="done",
        phase="done",
        message="Done",
        result={"analysis": result.to_dict()},
        created_at=created_at,
        updated_at=created_at,
        label="voice.wav",
    )
    web_api._get_job_store().create(job)


def _seed_raw_done_job(
    *,
    job_id: str,
    created_at: str,
    result: dict,
) -> None:
    path = web_api._get_job_store().artifact_path(job_id, "voice.wav")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"RIFF")
    job = Job.new(
        id=job_id,
        input={},
        audio_path=str(path),
        filename="voice.wav",
    )
    job = job.with_updates(
        status="done",
        phase="done",
        message="Done",
        result=result,
        created_at=created_at,
        updated_at=created_at,
        label="voice.wav",
    )
    web_api._get_job_store().create(job)


def test_prom_instrument_endpoint_returns_scoring_metadata(client) -> None:
    resp = client.get("/api/v1/prom/tvq-mtf")

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["instrument"] == "TVQ-MtF / Trans Woman Voice Questionnaire"
    assert payload["item_count"] == 30
    assert payload["total_score_min"] == 30
    assert payload["total_score_max"] == 120
    assert payload["item_text_policy"] == "not_bundled_copyrighted_instrument_text"


def test_prom_response_create_and_list_round_trip(client) -> None:
    resp = client.post(
        "/api/v1/prom/tvq-mtf/responses",
        json={
            "responses": [2] * 30,
            "created_at": "2026-06-02T12:00:00+00:00",
            "notes": "practice week",
        },
    )

    assert resp.status_code == 201
    created = resp.json()
    assert created["score"]["total"] == 60
    assert created["score"]["mean"] == 2.0

    list_resp = client.get("/api/v1/prom/tvq-mtf/responses")

    assert list_resp.status_code == 200
    payload = list_resp.json()
    assert payload["schema_version"] == "tvq-mtf-response-list-v1"
    assert payload["items"][0]["id"] == created["id"]
    assert payload["items"][0]["notes"] == "practice week"


def test_prom_response_create_rejects_incomplete_payload(client) -> None:
    resp = client.post(
        "/api/v1/prom/tvq-mtf/responses",
        json={"responses": [1] * 29},
    )

    assert resp.status_code == 422
    assert resp.json()["code"] == "validation_failed"


def test_prom_trends_pair_responses_with_completed_analysis_history(client) -> None:
    client.post(
        "/api/v1/prom/tvq-mtf/responses",
        json={
            "responses": [3] * 30,
            "created_at": "2026-06-01T12:00:00+00:00",
        },
    )
    client.post(
        "/api/v1/prom/tvq-mtf/responses",
        json={
            "responses": [2] * 30,
            "created_at": "2026-06-02T12:00:00+00:00",
        },
    )
    _seed_done_job(
        job_id="job-1",
        created_at="2026-06-01T12:05:00+00:00",
        pitch_median=150.0,
    )
    _seed_done_job(
        job_id="job-2",
        created_at="2026-06-02T12:05:00+00:00",
        pitch_median=200.0,
    )

    resp = client.get("/api/v1/prom/tvq-mtf/trends")

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["schema_version"] == "prom-longitudinal-v1"
    assert payload["response_count"] == 2
    assert payload["analysis_count"] == 2
    assert payload["paired_count"] == 2
    assert payload["max_pairing_days"] == 30
    by_metric = {row["metric"]: row for row in payload["correlations"]}
    assert by_metric["pitch_median_hz"]["pearson_r"] == -1.0
    assert by_metric["pitch_median_hz"]["boundary"] == (
        "descriptive_correlation_only_not_causal_or_diagnostic"
    )


def test_prom_trends_analysis_limit_is_independent_from_response_limit(client) -> None:
    for day, score, job_id, pitch in [
        ("01", 3, "job-1", 150.0),
        ("02", 2, "job-2", 200.0),
    ]:
        client.post(
            "/api/v1/prom/tvq-mtf/responses",
            json={
                "responses": [score] * 30,
                "created_at": f"2026-06-{day}T12:00:00+00:00",
            },
        )
        _seed_done_job(
            job_id=job_id,
            created_at=f"2026-06-{day}T12:05:00+00:00",
            pitch_median=pitch,
        )

    resp = client.get("/api/v1/prom/tvq-mtf/trends?limit=2&analysis_limit=1")

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["response_count"] == 2
    assert payload["analysis_count"] == 1
    assert payload["paired_count"] == 1


def test_prom_trends_logs_and_skips_malformed_analysis(
    client,
    caplog: pytest.LogCaptureFixture,
) -> None:
    client.post(
        "/api/v1/prom/tvq-mtf/responses",
        json={
            "responses": [2] * 30,
            "created_at": "2026-06-02T12:00:00+00:00",
        },
    )
    _seed_raw_done_job(
        job_id="broken",
        created_at="2026-06-02T12:04:00+00:00",
        result={"analysis": {"not": "a valid result"}},
    )
    _seed_done_job(
        job_id="good",
        created_at="2026-06-02T12:05:00+00:00",
        pitch_median=200.0,
    )

    resp = client.get("/api/v1/prom/tvq-mtf/trends?analysis_limit=2")

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["analysis_count"] == 1
    assert "Skipping malformed analysis broken" in caplog.text
