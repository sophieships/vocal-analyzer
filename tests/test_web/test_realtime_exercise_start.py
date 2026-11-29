"""Realtime start with an exercise definition: every malformed field is a contract error."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from vocal_analyzer.realtime.models import RealtimeConfig
from vocal_analyzer.web.app import create_app


def test_realtime_start_rejects_stale_definition_contract():
    with TestClient(create_app()) as client:
        exercise = client.get("/api/v1/exercises").json()["items"][0]
        exercise["schema_version"] = "exercise-definition-v1"
        with client.websocket_connect("/api/v1/realtime/ws") as websocket:
            websocket.send_json(
                {
                    "type": "start",
                    "config": {
                        **RealtimeConfig().to_dict(),
                        "exercise": exercise,
                    },
                }
            )
            error = websocket.receive_json()
            assert error["type"] == "error"
            assert error["error"]["code"] == "validation_failed"
            assert "schema_version must be 'exercise-definition-v2'" in error["error"]["message"]


@pytest.mark.parametrize(
    ("sequence", "field"),
    [
        ({"segments": [{}]}, "id"),
        ({"segments": [{"id": "a", "extra": 1}]}, "extra"),
        ({"segments": ["a"]}, "segment"),
        ({"title": None}, "title"),
    ],
)
def test_realtime_start_reports_malformed_segment_fields(sequence, field):
    with TestClient(create_app()) as client:
        exercise = client.get("/api/v1/exercises").json()["items"][0]
        item = {
            "id": "sequence",
            "title": "Sequence",
            "segments": [{"id": "a"}],
            "end": "stop",
            "start": "first",
            **sequence,
        }
        if item["title"] is None:
            del item["title"]
        exercise["sequences"] = [item]
        with client.websocket_connect("/api/v1/realtime/ws") as websocket:
            websocket.send_json(
                {
                    "type": "start",
                    "config": {
                        **RealtimeConfig().to_dict(),
                        "exercise": exercise,
                    },
                }
            )
            error = websocket.receive_json()
            assert error["error"]["code"] == "validation_failed"
            assert field in error["error"]["message"]


@pytest.mark.parametrize("field", ["tolerance", "duration_s", "targets", "id"])
def test_realtime_start_reports_missing_definition_fields(field):
    with TestClient(create_app()) as client:
        exercise = client.get("/api/v1/exercises").json()["items"][0]
        del exercise[field]
        with client.websocket_connect("/api/v1/realtime/ws") as websocket:
            websocket.send_json(
                {
                    "type": "start",
                    "config": {
                        **RealtimeConfig().to_dict(),
                        "exercise": exercise,
                    },
                }
            )
            error = websocket.receive_json()
            assert error["error"]["code"] == "validation_failed"
            assert field in error["error"]["message"]


@pytest.mark.parametrize(
    ("points", "field"),
    [
        ([{}], "syllable_points.time_s"),
        (["bad"], "syllable_points"),
        ([{"time_s": 0}], "syllable_points.value"),
        ([{"time_s": "bad", "value": 180}], "syllable_points.time_s"),
        ([{"time_s": 0, "value": "bad"}], "syllable_points.value"),
        ([{"time_s": False, "value": 180}], "syllable_points.time_s"),
    ],
)
def test_realtime_start_reports_malformed_syllable_points(points, field):
    with TestClient(create_app()) as client:
        exercise = client.get("/api/v1/exercises").json()["items"][0]
        exercise["syllable_points"] = points
        with client.websocket_connect("/api/v1/realtime/ws") as websocket:
            websocket.send_json(
                {
                    "type": "start",
                    "config": {
                        **RealtimeConfig().to_dict(),
                        "exercise": exercise,
                    },
                }
            )
            error = websocket.receive_json()
            assert error["error"]["code"] == "validation_failed"
            assert field in error["error"]["message"]
