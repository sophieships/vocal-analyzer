"""Tests for the realtime WebSocket API."""

from __future__ import annotations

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
        assert message["error"]["message"] == (
            "sample_rate_hz must be between 8000 and 192000"
        )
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
