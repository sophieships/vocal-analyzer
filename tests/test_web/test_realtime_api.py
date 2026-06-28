"""Tests for the realtime WebSocket API."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tests.helpers.streaming_audio import sine_wave
from vocal_analyzer.realtime.models import (
    REALTIME_PACKET_SCHEMA,
    RealtimeConfig,
    RealtimePacket,
)
from vocal_analyzer.web.app import create_app


def test_realtime_websocket_streams_fixture_pcm_to_packets() -> None:
    fixture = sine_wave(
        frequency_hz=180.0,
        sample_rate_hz=16_000,
        duration_s=0.100,
    )
    config = RealtimeConfig(
        sample_rate_hz=fixture.sample_rate_hz,
        enabled_metrics=("levels", "pitch", "rolling_pitch"),
    )

    with (
        TestClient(create_app()) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        websocket.send_json(
            {
                "type": "start",
                "config": {
                    **config.to_dict(),
                    "profile": "feminine_reference",
                },
            }
        )
        assert websocket.receive_json()["type"] == "started"

        websocket.send_bytes(fixture.samples.astype("<f4").tobytes())
        packets: list[RealtimePacket] = []
        while len(packets) < 5:
            message = websocket.receive_json()
            assert message["type"] == "packet"
            packets.append(RealtimePacket.from_dict(message["packet"]))

        packet = packets[-1]
        assert packet.schema_version == REALTIME_PACKET_SCHEMA
        assert {packet.input.sample_count for packet in packets} == {
            round(config.packet_duration_s * fixture.sample_rate_hz)
        }
        assert packet.frame.f0_hz == pytest.approx(180.0, abs=2.0)
        assert packet.rolling is not None

        websocket.send_json({"type": "discard"})
        while True:
            message = websocket.receive_json()
            if message["type"] == "discarded":
                break
            assert message["type"] == "packet"


def test_realtime_stop_with_hold_finalizes_audio_without_submitting(tmp_path, monkeypatch) -> None:
    """A start message carrying finalize {mode: hold, label} makes stop write
    the durable WAV and create the job in the 'held' status — analysis is
    deliberately NOT submitted (that is the Save decision) and the session
    list never shows the held take."""
    from vocal_analyzer.storage.jobs import JobStore
    from vocal_analyzer.web import api

    store = JobStore(tmp_path / "jobstore")
    monkeypatch.setattr(api, "_job_store", store)
    submitted: list[str] = []
    monkeypatch.setattr(api._executor, "submit", lambda *a, **k: submitted.append("analysis"))

    fixture = sine_wave(
        frequency_hz=180.0,
        sample_rate_hz=16_000,
        duration_s=1.5,  # past MIN_DURATION_SECONDS so finalize succeeds
    )
    config = RealtimeConfig(
        sample_rate_hz=fixture.sample_rate_hz,
        enabled_metrics=("levels", "pitch"),
    )

    with (
        TestClient(create_app()) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        websocket.send_json(
            {
                "type": "start",
                "config": config.to_dict(),
                "finalize": {"mode": "hold", "label": "Pitch glide"},
            }
        )
        assert websocket.receive_json()["type"] == "started"

        websocket.send_bytes(fixture.samples.astype("<f4").tobytes())
        websocket.send_json({"type": "stop"})
        while True:
            message = websocket.receive_json()
            if message["type"] == "stopped":
                break
            assert message["type"] == "packet"

        assert message["held"] is True
        job_id = message["job_id"]

        job = store.get(job_id)
        assert job is not None
        assert job.status == "held"
        assert job.label == "Pitch glide"
        assert job.audio_path is not None
        assert Path(job.audio_path).exists()
        assert submitted == []  # analysis waits for the Save decision

        sessions = client.get("/api/v1/sessions").json()
        assert all(item["id"] != job_id for item in sessions["items"])


def test_realtime_stop_without_hold_keeps_submitting(tmp_path, monkeypatch) -> None:
    """The default stop path (no finalize block) still submits analysis
    immediately — the live-preview dashboard flow is unchanged."""
    from vocal_analyzer.storage.jobs import JobStore
    from vocal_analyzer.web import api

    store = JobStore(tmp_path / "jobstore")
    monkeypatch.setattr(api, "_job_store", store)
    submitted: list[str] = []
    monkeypatch.setattr(api._executor, "submit", lambda *a, **k: submitted.append("analysis"))

    fixture = sine_wave(frequency_hz=180.0, sample_rate_hz=16_000, duration_s=1.5)
    config = RealtimeConfig(
        sample_rate_hz=fixture.sample_rate_hz,
        enabled_metrics=("levels", "pitch"),
    )

    with (
        TestClient(create_app()) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        websocket.send_json({"type": "start", "config": config.to_dict()})
        assert websocket.receive_json()["type"] == "started"
        websocket.send_bytes(fixture.samples.astype("<f4").tobytes())
        websocket.send_json({"type": "stop"})
        while True:
            message = websocket.receive_json()
            if message["type"] == "stopped":
                break
            assert message["type"] == "packet"

        assert "held" not in message
        job = store.get(message["job_id"])
        assert job is not None
        assert job.status == "queued"
        assert submitted == ["analysis"]


def test_realtime_duration_cap_with_hold_finalizes_held_job(tmp_path, monkeypatch) -> None:
    """A hold-mode session that hits the absolute (wall) cap — without an
    explicit stop — must still create a *held* job, exactly like explicit stop.

    This pins ``hold_final_audio``'s promise that *every* finalize path (explicit
    stop AND the idle/duration caps) holds the take. Only explicit stop was
    covered before. If this regressed, a practice take that hit a cap would be
    auto-analyzed and persisted as a ``queued`` job without the user's Save, and
    the client's Discard DELETE would 404 because the job is queued, not held.
    """
    from vocal_analyzer.storage.jobs import JobStore
    from vocal_analyzer.web import api, realtime_api

    store = JobStore(tmp_path / "jobstore")
    monkeypatch.setattr(api, "_job_store", store)
    submitted: list[str] = []
    monkeypatch.setattr(api._executor, "submit", lambda *a, **k: submitted.append("analysis"))
    # Lower the wall cap so the receive loop trips the absolute-duration cap on
    # the receive that follows the audio frame; keep the idle cap high so the
    # fired cap is unambiguously the duration cap.
    monkeypatch.setattr(realtime_api, "REALTIME_IDLE_TIMEOUT_S", 5.0)
    monkeypatch.setattr(realtime_api, "REALTIME_WALL_TIMEOUT_S", 0.2)

    fixture = sine_wave(
        frequency_hz=180.0,
        sample_rate_hz=16_000,
        duration_s=1.5,  # past MIN_DURATION_SECONDS so finalize keeps the take
    )
    config = RealtimeConfig(
        sample_rate_hz=fixture.sample_rate_hz,
        enabled_metrics=("levels", "pitch"),
    )

    with (
        TestClient(create_app()) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        websocket.send_json(
            {
                "type": "start",
                "config": config.to_dict(),
                "finalize": {"mode": "hold", "label": "Pitch glide"},
            }
        )
        assert websocket.receive_json()["type"] == "started"

        # Send the audio, then stop sending: the next server-side receive trips
        # the wall cap and finalizes via _finalize_and_send_stop — no explicit
        # stop control is sent.
        websocket.send_bytes(fixture.samples.astype("<f4").tobytes())
        while True:
            message = websocket.receive_json()
            if message["type"] == "stopped":
                break
            assert message["type"] == "packet"

    # The cap-triggered finalize held the take and labelled the stopped frame
    # with the cap reason, just like explicit stop holds it.
    assert message["held"] is True
    assert message["reason"] == "duration_cap"

    job = store.get(message["job_id"])
    assert job is not None
    assert job.status == "held"
    assert job.label == "Pitch glide"
    assert job.audio_path is not None
    assert Path(job.audio_path).exists()
    assert submitted == []  # a held take is never auto-analyzed by a cap

    # The held take stays out of the session list until the user Saves it.
    sessions = client.get("/api/v1/sessions").json()
    assert all(item["id"] != message["job_id"] for item in sessions["items"])


def test_realtime_websocket_rejects_bad_config_with_structured_error() -> None:
    with (
        TestClient(create_app()) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        websocket.send_json(
            {
                "type": "start",
                "config": {"sample_rate_hz": 1, "channel_count": 1},
            }
        )
        message = websocket.receive_json()

        assert message["type"] == "error"
        assert message["error"]["code"] == "validation_failed"
        assert message["error"]["message"] == ("sample_rate_hz must be between 8000 and 192000")
        with pytest.raises(WebSocketDisconnect):
            websocket.receive_json()


def test_realtime_websocket_requires_start_before_binary_pcm() -> None:
    with (
        TestClient(create_app()) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        websocket.send_bytes(b"\x00\x00\x00\x00")
        message = websocket.receive_json()

        assert message["type"] == "error"
        assert message["error"]["code"] == "realtime_protocol_error"
        with pytest.raises(WebSocketDisconnect):
            websocket.receive_json()


def test_realtime_router_does_not_change_existing_rest_routes() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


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
    from vocal_analyzer.web.realtime_api import _finalize_intent_from_start_message

    payload = {"type": "start"}
    if finalize is not None:
        payload["finalize"] = finalize

    assert _finalize_intent_from_start_message(payload) == expected
