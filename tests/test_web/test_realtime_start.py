"""Tests for parsing the realtime session start message."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from vocal_analyzer.web.app import create_app
from vocal_analyzer.web.realtime_start import finalize_intent_from_start_message


@pytest.mark.parametrize(
    ("finalize", "expected"),
    [
        ({"mode": "hold"}, (True, None)),
        ({"mode": "hold", "label": "  Pitch glide  "}, (True, "Pitch glide")),
        ({"mode": "hold", "label": "x" * 300}, (True, "x" * 120)),
        ({"mode": "hold", "label": 42}, (True, None)),
        ({"mode": "hold", "label": ""}, (True, None)),
        ({"mode": "submit"}, (False, None)),
        ({"mode": "Hold"}, (False, None)),  # exact match only
        ("hold", (False, None)),  # not a mapping
        (None, (False, None)),
    ],
)
def test_finalize_intent_parser_tolerates_malformed_blocks(finalize, expected) -> None:
    """Anything other than a well-formed {mode: 'hold'} keeps the default
    submit-on-stop behaviour; labels are trimmed, capped, and only strings."""
    payload = {"type": "start"}
    if finalize is not None:
        payload["finalize"] = finalize

    assert finalize_intent_from_start_message(payload) == expected


@pytest.mark.parametrize("record_id", ["", "0123456789ab", "take-921", 921])
def test_realtime_start_refuses_a_finalize_record_id_other_than_a_lowercase_uuid(
    tmp_path, monkeypatch, record_id
) -> None:
    from vocal_analyzer.storage.jobs import JobStore
    from vocal_analyzer.web import analysis_runtime

    store = JobStore(tmp_path / "jobstore")
    monkeypatch.setattr(analysis_runtime, "_job_store", store)
    with (
        TestClient(create_app()) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        websocket.send_json(
            {
                "type": "start",
                "config": {"sample_rate_hz": 16_000},
                "finalize": {"mode": "hold", "record_id": record_id},
            }
        )
        message = websocket.receive_json()

        assert message["type"] == "error"
        assert message["error"]["code"] == "validation_failed"
        with pytest.raises(WebSocketDisconnect):
            websocket.receive_json()
    assert store.list() == ([], None)
