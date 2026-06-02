from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vocal_analyzer.storage.listening_tests import ListeningTestStore
from vocal_analyzer.web import listening_test_api
from vocal_analyzer.web.app import create_app


def _write_api_manifest(root: Path) -> None:
    stimuli_dir = root / "stimuli"
    stimuli_dir.mkdir(parents=True)
    payloads = {
        "calibration": b"CAL",
        "voice-a": b"A",
        "voice-b": b"B",
        "voice-c": b"C",
        "attention": b"CHECK",
    }
    for name, payload in payloads.items():
        (stimuli_dir / f"{name}.wav").write_bytes(payload)
    (root / "stimuli.v1.json").write_text(
        json.dumps(
            {
                "schema_version": "1",
                "stimuli": [
                    {
                        "id": "calibration",
                        "audio_path": "stimuli/calibration.wav",
                        "calibration": True,
                    },
                    {
                        "id": "voice-a",
                        "audio_path": "stimuli/voice-a.wav",
                        "metadata": {"sampling_bucket": "low"},
                    },
                    {
                        "id": "voice-b",
                        "audio_path": "stimuli/voice-b.wav",
                        "metadata": {"sampling_bucket": "mid"},
                    },
                    {
                        "id": "voice-c",
                        "audio_path": "stimuli/voice-c.wav",
                        "metadata": {"sampling_bucket": "high"},
                    },
                    {
                        "id": "attention",
                        "audio_path": "stimuli/attention.wav",
                        "attention_check": {"expected_response": "masculine"},
                    },
                ],
            }
        )
    )


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    store = ListeningTestStore(tmp_path / "listening")
    _write_api_manifest(store.root)
    monkeypatch.setattr(listening_test_api, "_listening_store", store)
    with TestClient(create_app()) as test_client:
        yield test_client


def _start_session(client: TestClient, *, seed: str = "alpha") -> dict:
    response = client.post(
        "/api/v1/listening-tests/sessions",
        json={
            "consented": True,
            "rater_group": "cis",
            "participant_token": "local-rater",
            "randomization_seed": seed,
        },
    )
    assert response.status_code == 201
    return response.json()


def test_listening_session_randomizes_trials_and_keeps_payload_blind(
    client: TestClient,
) -> None:
    payload = _start_session(client)

    assert payload["schema_version"] == "1"
    assert payload["trial_count"] == 5
    assert payload["calibration_count"] == 1
    assert payload["trials"][0]["kind"] == "calibration"
    assert {trial["kind"] for trial in payload["trials"]} == {"calibration", "trial"}
    assert "stimulus_id" not in payload["trials"][0]
    assert "audio_path" not in payload["trials"][0]
    assert "expected_response" not in json.dumps(payload)
    assert "attention_check" not in json.dumps(payload)
    assert "attention_check_count" not in payload

    audio_order = [client.get(trial["audio_url"]).content for trial in payload["trials"]]
    assert audio_order[0] == b"CAL"
    assert audio_order[1:] != [b"A", b"B", b"C", b"CHECK"]


def test_listening_api_rejects_missing_consent(client: TestClient) -> None:
    response = client.post(
        "/api/v1/listening-tests/sessions",
        json={"consented": False},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "consent_required"


def test_community_validation_status_reports_task_limits(client: TestClient) -> None:
    response = client.get("/api/v1/listening-tests/community/status")

    assert response.status_code == 200
    payload = response.json()
    assert payload["available"] is True
    assert "rating_count" not in payload
    assert "calibration_count" not in payload
    assert payload["default_max_rating_trials"] == 12
    assert payload["sessions_per_day"] == 1
    assert payload["balance_by_metadata_key"] == "sampling_bucket"


def test_community_validation_session_is_limited_blind_and_rate_limited(
    client: TestClient,
) -> None:
    participant_token = "community-rater-token"

    response = client.post(
        "/api/v1/listening-tests/community/sessions",
        json={
            "consented": True,
            "rater_group": "nonbinary",
            "participant_token": participant_token,
            "randomization_seed": "alpha",
            "max_rating_trials": 2,
        },
    )

    assert response.status_code == 201
    payload = response.json()
    assert payload["collection_mode"] == "community_validation"
    assert payload["max_rating_trials"] == 2
    assert payload["trial_count"] == 4
    assert len([trial for trial in payload["trials"] if trial["kind"] == "trial"]) == 3
    assert "stimulus_id" not in payload["trials"][0]
    assert "attention_check" not in json.dumps(payload)

    stored_session = listening_test_api._get_listening_store().get_session(
        payload["session_id"]
    )
    session_text = (
        listening_test_api._get_listening_store().sessions_dir
        / f"{payload['session_id']}.json"
    ).read_text()
    assert stored_session.participant_hash == hashlib.sha256(
        participant_token.encode()
    ).hexdigest()
    assert participant_token not in session_text
    assert stored_session.balance_by_metadata_key == "sampling_bucket"
    assert len([trial for trial in stored_session.trials if trial.kind == "rating"]) == 2

    second = client.post(
        "/api/v1/listening-tests/community/sessions",
        json={
            "consented": True,
            "participant_token": participant_token,
            "randomization_seed": "beta",
        },
    )
    assert second.status_code == 429
    assert second.json()["code"] == "listening_rate_limited"


def test_community_validation_session_rejects_missing_consent(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/v1/listening-tests/community/sessions",
        json={
            "consented": False,
            "participant_token": "community-rater-token",
        },
    )

    assert response.status_code == 422
    assert response.json()["code"] == "consent_required"


def test_listening_attention_check_failure_excludes_session(
    client: TestClient,
) -> None:
    payload = _start_session(client)
    stored_session = listening_test_api._get_listening_store().get_session(
        payload["session_id"]
    )
    attention_trial_id = next(
        trial.id for trial in stored_session.trials if trial.kind == "attention_check"
    )

    response = client.post(
        "/api/v1/listening-tests/sessions/"
        f"{payload['session_id']}/trials/{attention_trial_id}/ratings",
        json={"perceived_gender": "feminine", "confidence": 3},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "listening_attention_check_failed"
    session = client.get(
        f"/api/v1/listening-tests/sessions/{payload['session_id']}"
    ).json()
    assert session["session_excluded"] is True
    assert "attention_failed" not in session
    assert listening_test_api._get_listening_store().list_ratings() == []


def test_listening_rating_writes_schema_versioned_record(client: TestClient) -> None:
    payload = _start_session(client)
    stored_session = listening_test_api._get_listening_store().get_session(
        payload["session_id"]
    )
    rating_trial_id = next(
        trial.id for trial in stored_session.trials if trial.kind == "rating"
    )
    rating_trial = next(
        trial for trial in payload["trials"] if trial["trial_id"] == rating_trial_id
    )

    response = client.post(
        "/api/v1/listening-tests/sessions/"
        f"{payload['session_id']}/trials/{rating_trial['trial_id']}/ratings",
        json={
            "perceived_gender": "androgynous",
            "confidence": 4,
            "reaction_time_ms": 900,
        },
    )

    assert response.status_code == 201
    stored = listening_test_api._get_listening_store().list_ratings()
    assert len(stored) == 1
    assert stored[0].schema_version == "1"
    assert stored[0].trial_id == rating_trial["trial_id"]
    assert stored[0].perceived_gender == "androgynous"
    assert response.json()["trial_kind"] == "trial"
    assert response.json()["session"]["rated_count"] == 1
