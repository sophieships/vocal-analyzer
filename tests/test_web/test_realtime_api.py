"""Tests for the realtime WebSocket API."""

from __future__ import annotations

import asyncio
import json
import wave
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect, WebSocketState

from tests.helpers.streaming_audio import sine_wave
from vocal_analyzer.exercises.models import ExerciseDefinition, ExerciseTargetPoint
from vocal_analyzer.realtime.models import (
    REALTIME_PACKET_BATCH_TYPE,
    REALTIME_PACKET_SCHEMA,
    RealtimeConfig,
    RealtimePacket,
)
from vocal_analyzer.web import realtime_api, realtime_connection, realtime_streaming
from vocal_analyzer.web.app import create_app
from vocal_analyzer.web.realtime_sessions import RealtimeSession, RealtimeSessionManager


def test_realtime_websocket_streams_fixture_pcm_to_packets() -> None:
    fixture = sine_wave(
        frequency_hz=180.0,
        sample_rate_hz=16_000,
        duration_s=0.200,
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
        while len(packets) < 10:
            message = websocket.receive_json()
            assert message["type"] == "packet_batch"
            packets.extend(RealtimePacket.from_dict(p) for p in message["packets"])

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
            assert message["type"] == "packet_batch"


def test_realtime_session_scores_its_exercise_in_each_packet() -> None:
    """A 200 Hz tone against a 200 Hz hold scores near 1.

    The score is 1 - |f0 - 200| / (2 * 20 Hz), so an estimate within 2 Hz of the tone
    scores at least 1 - 2 / 40 = 0.95 and lies within the 20 Hz tolerance.
    """
    exercise = ExerciseDefinition(
        id="hold-200",
        title="Hold 200 Hz",
        kind="constant_pitch",
        metric="pitch_hz",
        duration_s=4.0,
        tolerance=20.0,
        targets=(ExerciseTargetPoint(0.0, 200.0),),
    )
    fixture = sine_wave(frequency_hz=200.0, sample_rate_hz=16_000, duration_s=0.500)
    config = RealtimeConfig(
        sample_rate_hz=fixture.sample_rate_hz,
        enabled_metrics=("levels", "pitch"),
        exercise=exercise,
    )

    with (
        TestClient(create_app()) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        websocket.send_json({"type": "start", "config": config.to_dict()})
        assert websocket.receive_json()["type"] == "started"
        websocket.send_bytes(fixture.samples.astype("<f4").tobytes())
        packets: list[RealtimePacket] = []
        while len(packets) < 25:
            message = websocket.receive_json()
            assert message["type"] == "packet_batch"
            packets.extend(RealtimePacket.from_dict(p) for p in message["packets"])
        websocket.send_json({"type": "discard"})
        while websocket.receive_json()["type"] != "discarded":
            pass

    scores = [packet.exercise for packet in packets]
    assert all(score is not None and score.exercise_id == "hold-200" for score in scores)
    assert all(score is not None and score.target_value == 200.0 for score in scores)
    last = scores[-1]
    assert last is not None
    assert last.observed_value == pytest.approx(200.0, abs=2.0)
    assert last.within_target is True
    assert last.score >= 0.95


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
        assert "sample_rate_hz" in message["error"]["message"]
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


def test_realtime_packets_arrive_as_batch_frames() -> None:
    """The wire carries ``packet_batch`` frames, not per-packet ``packet`` frames.

    Each frame is ``{"type": "packet_batch", "packets": [...]}`` and every packet
    in it round-trips through :meth:`RealtimePacket.from_dict`.
    """
    fixture = sine_wave(frequency_hz=180.0, sample_rate_hz=16_000, duration_s=0.100)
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
        seen = 0
        while seen < 3:
            message = websocket.receive_json()
            assert message["type"] == REALTIME_PACKET_BATCH_TYPE
            assert "packet" not in message
            batch = message["packets"]
            assert isinstance(batch, list) and batch
            for raw in batch:
                RealtimePacket.from_dict(raw)
            seen += len(batch)

        websocket.send_json({"type": "discard"})


class _FakePacket:
    """Minimal stand-in whose ``to_dict`` marks its position in a drain."""

    def __init__(self, index: int) -> None:
        self._index = index

    def to_dict(self) -> dict[str, int]:
        return {"index": self._index}


def test_send_session_packets_coalesces_a_drain_into_one_frame() -> None:
    """A drain that yields N packets must produce exactly one ``send_json`` call.

    This is the per-drain batching invariant the perf work rests on: the wire
    goes from ~N sends per drain to one, while carrying the same N packets.
    """
    stop_event = asyncio.Event()
    drained_packets = [_FakePacket(0), _FakePacket(1), _FakePacket(2)]

    class _FakeSession:
        def __init__(self) -> None:
            self._drained = False

        def drain_packets(self) -> list[_FakePacket]:
            if self._drained:
                return []
            self._drained = True
            # Stop after this drain so the sender loop exits deterministically.
            stop_event.set()
            return drained_packets

        @property
        def has_pending_output(self) -> bool:
            return False

        @property
        def error(self) -> BaseException | None:
            return None

    sent: list[dict] = []

    class _FakeWebSocket:
        application_state = WebSocketState.CONNECTED

        async def send_json(self, payload: dict) -> None:
            sent.append(payload)

    asyncio.run(
        realtime_streaming.send_session_packets(_FakeWebSocket(), _FakeSession(), stop_event)
    )

    assert len(sent) == 1
    assert sent[0]["type"] == REALTIME_PACKET_BATCH_TYPE
    assert sent[0]["packets"] == [{"index": 0}, {"index": 1}, {"index": 2}]


async def _run_websocket(app, messages, send):
    incoming = asyncio.Queue()
    incoming.put_nowait({"type": "websocket.connect"})
    for message in messages:
        incoming.put_nowait({"type": "websocket.receive", **message})
    await app(
        {
            "type": "websocket",
            "path": "/api/v1/realtime/ws",
            "scheme": "ws",
            "subprotocols": [],
            "headers": [(b"host", b"testserver")],
            "query_string": b"",
        },
        incoming.get,
        send,
    )


_START = {
    "text": json.dumps(
        {
            "type": "start",
            "config": {"sample_rate_hz": 16_000, "enabled_metrics": ["levels"]},
            "finalize": {"mode": "hold"},
        }
    )
}


@pytest.mark.parametrize("interruption", ["disconnect", "cancel", "deadline"])
def test_interrupted_start_ack_releases_both_capture_slots(tmp_path, monkeypatch, interruption):
    manager = RealtimeSessionManager(max_active_sessions=2)
    recorder_type = realtime_api.PcmRecorder
    monkeypatch.setattr(realtime_api, "realtime_session_manager", manager)
    monkeypatch.setattr(
        realtime_api, "PcmRecorder", lambda **kwargs: recorder_type(temp_dir=tmp_path, **kwargs)
    )
    if interruption == "deadline":
        monkeypatch.setattr(realtime_api, "REALTIME_WALL_TIMEOUT_S", 0.15)

    async def exercise():
        app = create_app()
        started = [asyncio.Event(), asyncio.Event()]

        async def pause_ack(message, ready):
            if message["type"] != "websocket.send":
                return
            assert json.loads(message["text"])["type"] == "started"
            ready.set()
            if interruption == "disconnect":
                raise OSError("peer closed")
            await asyncio.Future()

        tasks = [
            asyncio.create_task(
                _run_websocket(
                    app, [_START], lambda message, ready=ready: pause_ack(message, ready)
                )
            )
            for ready in started
        ]
        try:
            await asyncio.wait_for(
                asyncio.gather(*(ready.wait() for ready in started)), timeout=0.5
            )
            if interruption == "cancel":
                assert len(list(tmp_path.glob("*.pcm"))) == 2
                for task in tasks:
                    task.cancel()
            results = await asyncio.wait_for(
                asyncio.gather(*tasks, return_exceptions=True), timeout=0.5
            )
            if interruption == "cancel":
                assert all(isinstance(result, asyncio.CancelledError) for result in results)
            else:
                assert results == [None, None]
            assert list(tmp_path.iterdir()) == []
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

        sent = []

        async def capture(message):
            if message["type"] == "websocket.send":
                sent.append(json.loads(message["text"])["type"])

        await asyncio.wait_for(
            asyncio.gather(
                *(
                    _run_websocket(app, [_START, {"text": '{"type": "discard"}'}], capture)
                    for _ in range(2)
                )
            ),
            timeout=0.75,
        )
        assert sorted(sent) == ["discarded", "discarded", "started", "started"]
        assert list(tmp_path.iterdir()) == []

    asyncio.run(exercise())


@pytest.mark.parametrize("stalled", ["interrupted", "stopped"])
def test_stalled_finalization_sends_preserve_held_audio(analysis_store, monkeypatch, stalled):
    class FailingAnalyzer:
        def accept_samples(self, *args, **kwargs):
            raise RuntimeError("preview failed")

    def session_factory(config, **kwargs):
        return RealtimeSession(config, analyzer_factory=lambda _: FailingAnalyzer(), **kwargs)

    monkeypatch.setattr(
        realtime_api,
        "realtime_session_manager",
        RealtimeSessionManager(max_active_sessions=1, session_factory=session_factory),
    )
    monkeypatch.setattr(realtime_streaming, "REALTIME_WRITE_TIMEOUT_S", 0.05, raising=False)
    fixture = sine_wave(sample_rate_hz=16_000, duration_s=1.25)
    sent = []

    async def send(message):
        if message["type"] == "websocket.close":
            sent.append({"type": "close"})
            await asyncio.Future()
        if message["type"] == "websocket.send":
            payload = json.loads(message["text"])
            sent.append(payload)
            if payload["type"] == stalled:
                await asyncio.Future()

    async def exercise():
        await asyncio.wait_for(
            _run_websocket(
                create_app(job_store=analysis_store),
                [_START, {"bytes": fixture.samples.astype("<f4").tobytes()}],
                send,
            ),
            timeout=0.75,
        )

    asyncio.run(exercise())
    expected = ["started", "interrupted", "stopped"]
    if stalled == "interrupted":
        expected.append("close")
    assert [message["type"] for message in sent] == expected
    job = analysis_store.get(sent[2]["job_id"])
    assert job.status == "held"
    with wave.open(str(analysis_store.resolve_audio_path(job.id, job.audio_path))) as audio:
        assert audio.getnframes() == 20_000


def test_recorder_writer_flushes_every_frame_in_submission_order() -> None:
    """The ordered background writer must persist all frames in capture order
    when finalize flushes it (M13)."""
    import numpy as np

    class _CollectingRecorder:
        def __init__(self) -> None:
            self.appended: list[list[float]] = []

        def append_samples(self, samples) -> None:
            self.appended.append([float(v) for v in np.asarray(samples).ravel()])

    recorder = _CollectingRecorder()

    async def run() -> None:
        writer = realtime_connection.RecorderWriter(recorder)  # type: ignore[arg-type]
        for index in range(5):
            writer.submit(np.array([float(index)], dtype="<f4"))
        await writer.flush_and_join()

    asyncio.run(run())

    assert recorder.appended == [[0.0], [1.0], [2.0], [3.0], [4.0]]


def test_recorder_writer_surfaces_disk_failure_instead_of_dropping() -> None:
    """A failed disk write must surface (not be silently swallowed) so a
    truncated recording is never finalized as if it were complete (M13)."""
    import numpy as np

    class _FailingRecorder:
        def append_samples(self, samples) -> None:
            raise OSError("disk full")

    recorder = _FailingRecorder()

    async def run() -> None:
        writer = realtime_connection.RecorderWriter(recorder)  # type: ignore[arg-type]
        writer.submit(np.array([0.0], dtype="<f4"))
        await writer.flush_and_join()

    with pytest.raises(OSError, match="disk full"):
        asyncio.run(run())


@pytest.mark.parametrize(
    "field,values",
    [
        ("rolling_window_s", [0, 0.001, 31, 1e6, 10**400, "bad"]),
        ("packet_duration_s", [0, 0.00001, 1.1, 1e6, 10**400, "bad"]),
        ("pitch_floor_hz", [10**400]),
        ("pitch_ceiling_hz", [10**400]),
        ("sample_rate_hz", [10**400]),
    ],
)
def test_realtime_rejects_unbounded_config_before_allocation(
    monkeypatch: pytest.MonkeyPatch, field: str, values: list[object]
) -> None:
    from vocal_analyzer.realtime import core_analyzer

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Built an analyzer for a rejected configuration")

    monkeypatch.setattr(
        core_analyzer, "vocal_analyzer_core", SimpleNamespace(StreamingAnalyzer=forbidden)
    )
    with TestClient(create_app(shared_secret=None)) as client:
        for value in values:
            with client.websocket_connect("/api/v1/realtime/ws") as ws:
                ws.send_json(
                    {
                        "type": "start",
                        "config": {
                            **RealtimeConfig(sample_rate_hz=48000).to_dict(),
                            field: value,
                        },
                    }
                )
                error = ws.receive_json()
                assert error["type"] == "error"
                assert error["error"]["code"] == "validation_failed"
