"""Tests for the realtime WebSocket API."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect, WebSocketState

from tests.helpers.streaming_audio import sine_wave
from vocal_analyzer.realtime.models import (
    REALTIME_PACKET_BATCH_TYPE,
    REALTIME_PACKET_SCHEMA,
    RealtimeConfig,
    RealtimePacket,
)
from vocal_analyzer.web import realtime_api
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


def test_realtime_stop_with_hold_finalizes_audio_without_submitting(tmp_path, monkeypatch) -> None:
    """A start message carrying finalize {mode: hold, label} makes stop write
    the durable WAV and create the job in the 'held' status — analysis is
    deliberately NOT submitted (that is the Save decision) and the session
    list never shows the held take."""
    from vocal_analyzer.storage.jobs import JobStore
    from vocal_analyzer.web import analysis_runtime

    store = JobStore(tmp_path / "jobstore")
    monkeypatch.setattr(analysis_runtime, "_job_store", store)
    submitted: list[str] = []
    monkeypatch.setattr(
        analysis_runtime._executor, "submit", lambda *a, **k: submitted.append("analysis")
    )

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
            assert message["type"] == "packet_batch"

        assert message["held"] is True
        job_id = message["job_id"]

        job = store.get(job_id)
        assert job is not None
        assert job.status == "held"
        assert job.label == "Pitch glide"
        assert store.resolve_audio_path(job.id, job.audio_path) is not None
        assert submitted == []  # analysis waits for the Save decision

        sessions = client.get("/api/v1/sessions").json()
        assert all(item["id"] != job_id for item in sessions["items"])


def test_realtime_stop_without_hold_keeps_submitting(tmp_path, monkeypatch) -> None:
    """The default stop path (no finalize block) still submits analysis
    immediately — the live-preview dashboard flow is unchanged."""
    from vocal_analyzer.storage.jobs import JobStore
    from vocal_analyzer.web import analysis_runtime

    store = JobStore(tmp_path / "jobstore")
    monkeypatch.setattr(analysis_runtime, "_job_store", store)
    submitted: list[str] = []
    monkeypatch.setattr(
        analysis_runtime._executor, "submit", lambda *a, **k: submitted.append("analysis")
    )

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
            assert message["type"] == "packet_batch"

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
    # Lower the wall cap so the receive loop trips the absolute-duration cap
    # shortly after connect; keep the idle cap high so the fired cap is
    # unambiguously the duration cap (timeout_s = min(idle, wall_remaining)).
    store, submitted, message = _run_held_session_until_cap_finalizes(
        tmp_path,
        monkeypatch,
        idle_timeout_s=5.0,
        wall_timeout_s=0.2,
    )

    # The cap-triggered finalize held the take and labelled the stopped frame
    # with the cap reason, just like explicit stop holds it.
    assert message["held"] is True
    assert message["reason"] == "duration_cap"

    job = store.get(message["job_id"])
    assert job is not None
    assert job.status == "held"
    assert job.label == "Pitch glide"
    assert store.resolve_audio_path(job.id, job.audio_path) is not None
    assert submitted == []  # a held take is never auto-analyzed by a cap


def test_realtime_idle_cap_with_hold_finalizes_held_job(tmp_path, monkeypatch) -> None:
    """The idle cap is a distinct trigger path from the wall cap, but it too must
    hold a hold-mode take (symmetry with ``..._duration_cap_with_hold...``).

    Guards against a regression that special-cased only one cap's finalize/hold
    handling. The wall cap is kept high so the fired cap is unambiguously idle.
    """
    # Lower the idle cap and keep the wall cap high so the receive loop times out
    # on idle (not duration); the fired cap is unambiguously the idle cap.
    store, submitted, message = _run_held_session_until_cap_finalizes(
        tmp_path,
        monkeypatch,
        idle_timeout_s=0.2,
        wall_timeout_s=5.0,
    )

    assert message["held"] is True
    assert message["reason"] == "idle_timeout"

    job = store.get(message["job_id"])
    assert job is not None
    assert job.status == "held"
    assert job.label == "Pitch glide"
    assert store.resolve_audio_path(job.id, job.audio_path) is not None
    assert submitted == []  # a held take is never auto-analyzed by a cap


def _run_held_session_until_cap_finalizes(
    tmp_path,
    monkeypatch,
    *,
    idle_timeout_s: float,
    wall_timeout_s: float,
) -> tuple[object, list[str], dict]:
    """Start a hold-mode session, send one long-enough audio frame, then stop
    sending so the receive loop trips a cap and finalizes via
    ``_finalize_and_send_stop`` — no explicit ``stop`` control is sent.

    Returns the ``(JobStore, submitted, stopped_message)`` so the caller can
    assert the held-job outcome and which cap reason fired.
    """
    from vocal_analyzer.storage.jobs import JobStore
    from vocal_analyzer.web import analysis_runtime, realtime_api

    store = JobStore(tmp_path / "jobstore")
    monkeypatch.setattr(analysis_runtime, "_job_store", store)
    submitted: list[str] = []
    monkeypatch.setattr(
        analysis_runtime._executor, "submit", lambda *a, **k: submitted.append("analysis")
    )
    monkeypatch.setattr(realtime_api, "REALTIME_IDLE_TIMEOUT_S", idle_timeout_s)
    monkeypatch.setattr(realtime_api, "REALTIME_WALL_TIMEOUT_S", wall_timeout_s)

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

        websocket.send_bytes(fixture.samples.astype("<f4").tobytes())
        while True:
            message = websocket.receive_json()
            if message["type"] == "stopped":
                break
            assert message["type"] == "packet_batch"

        # The held take stays out of the session list until the user Saves it.
        sessions = client.get("/api/v1/sessions").json()
        assert all(item["id"] != message["job_id"] for item in sessions["items"])

    return store, submitted, message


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

    asyncio.run(realtime_api._send_session_packets(_FakeWebSocket(), _FakeSession(), stop_event))

    assert len(sent) == 1
    assert sent[0]["type"] == REALTIME_PACKET_BATCH_TYPE
    assert sent[0]["packets"] == [{"index": 0}, {"index": 1}, {"index": 2}]


def test_disconnect_during_started_ack_releases_the_session_slot() -> None:
    """A client that vanishes during the ``started`` acknowledgement must not
    leak the manager slot, worker thread, or recorder tempfile (H4).

    The send in ``_handle_text_message`` that acknowledges a freshly created
    session used to be the one unguarded send in the module: if it raised
    because the client had already disconnected, the exception propagated before
    the connection was handed back to the caller, so its ``finally`` cleaned up
    ``None`` and the just-created session leaked forever. Two of those and no new
    realtime session can start until the server restarts.
    """
    from vocal_analyzer.realtime.recorder import PcmRecorder

    manager = realtime_api.realtime_session_manager
    assert manager.active_count == 0

    created_recorders: list[PcmRecorder] = []
    original_recorder = realtime_api.PcmRecorder

    def _tracking_recorder(**kwargs: object) -> PcmRecorder:
        recorder = original_recorder(**kwargs)
        created_recorders.append(recorder)
        return recorder

    class _AckFailsWebSocket:
        application_state = WebSocketState.CONNECTED

        async def send_json(self, payload: dict) -> None:
            if payload.get("type") == "started":
                raise WebSocketDisconnect(code=1006)

        async def close(self, code: int = 1000) -> None:  # pragma: no cover - unused
            pass

    async def run() -> tuple[bool, object]:
        return await realtime_api._handle_text_message(
            _AckFailsWebSocket(),
            (
                '{"type": "start", "config": '
                '{"sample_rate_hz": 16000, "enabled_metrics": ["levels"]}}'
            ),
            None,
            None,
            asyncio.Event(),
        )

    realtime_api.PcmRecorder = _tracking_recorder  # type: ignore[misc]
    try:
        should_close, connection = asyncio.run(run())
    finally:
        realtime_api.PcmRecorder = original_recorder  # type: ignore[misc]

    # Caller is told to close, and is handed no connection to tear down again.
    assert should_close is True
    assert connection is None
    # The slot the create_session() call took is released again.
    assert manager.active_count == 0
    # The recorder's temp .pcm file was discarded, not leaked.
    assert created_recorders
    assert not created_recorders[0].raw_path.exists()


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
        writer = realtime_api._RecorderWriter(recorder)  # type: ignore[arg-type]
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
        writer = realtime_api._RecorderWriter(recorder)  # type: ignore[arg-type]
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
    from vocal_analyzer.realtime import ring_buffer

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Allocated ring buffer for rejected configuration")

    monkeypatch.setattr(ring_buffer.MonoRingBuffer, "__init__", forbidden)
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


@pytest.mark.parametrize(("sequence", "field"), [
    ({"segments": [{}]}, "id"),
    ({"segments": [{"id": "a", "extra": 1}]}, "extra"),
    ({"segments": ["a"]}, "segment"),
    ({"title": None}, "title"),
])
def test_realtime_start_reports_malformed_segment_fields(sequence, field):
    with TestClient(create_app()) as client:
        exercise = client.get("/api/v1/exercises").json()["items"][0]
        item = {"id": "sequence", "title": "Sequence", "segments": [{"id": "a"}],
                "end": "stop", "start": "first", **sequence}
        if item["title"] is None:
            del item["title"]
        exercise["sequences"] = [item]
        with client.websocket_connect("/api/v1/realtime/ws") as websocket:
            websocket.send_json({"type": "start", "config": {
                **RealtimeConfig().to_dict(), "exercise": exercise,
            }})
            error = websocket.receive_json()
            assert error["error"]["code"] == "validation_failed"
            assert field in error["error"]["message"]


@pytest.mark.parametrize(("points", "field"), [
    ([{}], "syllable_points.time_s"),
    (["bad"], "syllable_points"),
    ([{"time_s": 0}], "syllable_points.value"),
    ([{"time_s": "bad", "value": 180}], "syllable_points.time_s"),
    ([{"time_s": 0, "value": "bad"}], "syllable_points.value"),
    ([{"time_s": False, "value": 180}], "syllable_points.time_s"),
])
def test_realtime_start_reports_malformed_syllable_points(points, field):
    with TestClient(create_app()) as client:
        exercise = client.get("/api/v1/exercises").json()["items"][0]
        exercise["syllable_points"] = points
        with client.websocket_connect("/api/v1/realtime/ws") as websocket:
            websocket.send_json({"type": "start", "config": {
                **RealtimeConfig().to_dict(), "exercise": exercise,
            }})
            error = websocket.receive_json()
            assert error["error"]["code"] == "validation_failed"
            assert field in error["error"]["message"]
