"""Tests for realtime WebSocket finalization into normal analysis jobs."""

from __future__ import annotations

import contextlib
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.helpers.realtime_caps import set_caps_after_first_frame
from tests.helpers.streaming_audio import sine_wave
from tests.test_web.conftest import AnalysisExecutor
from vocal_analyzer.engine.audio import load_audio, validate_audio
from vocal_analyzer.realtime.models import RealtimeConfig
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web import (
    realtime_api,
    realtime_finalize,
)
from vocal_analyzer.web.app import create_app
from vocal_analyzer.web.realtime_sessions import RealtimeSession, RealtimeSessionManager


def _receive_until(websocket, message_type: str) -> dict:
    while True:
        message = websocket.receive_json()
        if message["type"] == message_type:
            return message
        assert message["type"] == "packet_batch"


def test_realtime_stop_finalizes_wav_and_submits_existing_job(
    tmp_path: Path,
) -> None:
    store = JobStore(tmp_path / "jobs")
    submitted: list[tuple] = []

    def submit_spy(_fn, job_id, audio_path, *args, **kwargs):
        submitted.append((job_id, audio_path))


    fixture = sine_wave(sample_rate_hz=16_000, duration_s=1.1)
    config = RealtimeConfig(
        sample_rate_hz=fixture.sample_rate_hz,
        enabled_metrics=("levels",),
    )

    with (
        TestClient(create_app(job_store=store, executor=AnalysisExecutor(submit_spy))) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        websocket.send_json(
            {
                "type": "start",
                "config": {
                    **config.to_dict(),
                    "profile": "masculine_reference",
                },
            }
        )
        assert websocket.receive_json()["type"] == "started"
        websocket.send_bytes(fixture.samples.astype("<f4").tobytes())
        websocket.send_json({"type": "stop"})

        stopped = _receive_until(websocket, "stopped")

    job_id = stopped["job_id"]
    job = store.get(job_id)

    assert job is not None
    assert job.filename == "realtime-session.wav"
    assert job.input == {
        "goal_profile": "masculine_reference",
        "pitch_floor": 75.0,
        "pitch_ceiling": 600.0,
    }
    audio_path = store.resolve_audio_path(job.id, job.audio_path)
    assert audio_path is not None
    info = validate_audio(load_audio(audio_path), audio_path)
    assert info.duration_seconds == 1.1
    assert submitted == [(job_id, audio_path)]


def test_realtime_stop_reports_too_short_recording(tmp_path: Path, monkeypatch) -> None:
    store = JobStore(tmp_path / 'jobs')
    fixture = sine_wave(sample_rate_hz=16_000, duration_s=0.2)

    with (
        TestClient(create_app(job_store=store, executor=AnalysisExecutor())) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        websocket.send_json(
            {
                "type": "start",
                "config": RealtimeConfig(
                    sample_rate_hz=16_000,
                    enabled_metrics=("levels",),
                ).to_dict(),
            }
        )
        assert websocket.receive_json()["type"] == "started"
        websocket.send_bytes(fixture.samples.astype("<f4").tobytes())
        websocket.send_json({"type": "stop"})

        message = _receive_until(websocket, "error")

    assert message["error"]["code"] == "realtime_audio_invalid"
    assert "too short" in message["error"]["message"]


def test_realtime_websocket_reports_active_session_limit(monkeypatch) -> None:
    manager = RealtimeSessionManager(max_active_sessions=1)
    monkeypatch.setattr(realtime_api, "realtime_session_manager", manager)
    config = RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels",))

    with (
        TestClient(create_app()) as client,
        client.websocket_connect("/api/v1/realtime/ws") as first,
    ):
        first.send_json({"type": "start", "config": config.to_dict()})
        assert first.receive_json()["type"] == "started"

        with client.websocket_connect("/api/v1/realtime/ws") as second:
            second.send_json({"type": "start", "config": config.to_dict()})
            message = second.receive_json()

        assert message["type"] == "error"
        assert message["error"]["code"] == "realtime_session_limit"
        first.send_json({"type": "discard"})
        assert _receive_until(first, "discarded")["type"] == "discarded"


def test_realtime_duration_cap_finalizes_recording(tmp_path: Path, monkeypatch) -> None:
    """Hitting the duration cap with analyzable audio finalizes the recording."""
    store = JobStore(tmp_path / "jobs")
    submitted: list[tuple] = []

    def submit_spy(_fn, job_id, audio_path, *args, **kwargs):
        submitted.append((job_id, audio_path))


    def factory(config: RealtimeConfig, **kwargs) -> RealtimeSession:
        return RealtimeSession(config, max_duration_s=1.0, **kwargs)

    manager = RealtimeSessionManager(session_factory=factory)
    monkeypatch.setattr(realtime_api, "realtime_session_manager", manager)
    fixture = sine_wave(sample_rate_hz=16_000, duration_s=1.2)

    with (
        TestClient(create_app(job_store=store, executor=AnalysisExecutor(submit_spy))) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        websocket.send_json(
            {
                "type": "start",
                "config": RealtimeConfig(
                    sample_rate_hz=16_000,
                    enabled_metrics=("levels",),
                ).to_dict(),
            }
        )
        assert websocket.receive_json()["type"] == "started"
        websocket.send_bytes(fixture.samples.astype("<f4").tobytes())
        stopped = _receive_until(websocket, "stopped")

    assert stopped["reason"] == "duration_cap"
    job = store.get(stopped["job_id"])
    assert job is not None
    assert job.filename == "realtime-session.wav"
    audio_path = store.resolve_audio_path(job.id, job.audio_path)
    assert audio_path is not None
    assert submitted == [(job.id, audio_path)]


def test_realtime_duration_cap_too_short_reports_timeout(monkeypatch) -> None:
    """A cap reached before there is analyzable audio is reported as a timeout."""

    def factory(config: RealtimeConfig, **kwargs) -> RealtimeSession:
        return RealtimeSession(config, max_duration_s=0.05, **kwargs)

    manager = RealtimeSessionManager(session_factory=factory)
    monkeypatch.setattr(realtime_api, "realtime_session_manager", manager)
    fixture = sine_wave(sample_rate_hz=16_000, duration_s=0.1)

    with (
        TestClient(create_app()) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        websocket.send_json(
            {
                "type": "start",
                "config": RealtimeConfig(
                    sample_rate_hz=16_000,
                    enabled_metrics=("levels",),
                ).to_dict(),
            }
        )
        assert websocket.receive_json()["type"] == "started"
        websocket.send_bytes(fixture.samples.astype("<f4").tobytes())
        message = _receive_until(websocket, "error")

    assert message["error"]["code"] == "realtime_timeout"
    assert "duration exceeded" in message["error"]["message"]


def test_realtime_cap_non_too_short_error_is_not_a_timeout(monkeypatch) -> None:
    """A non-too-short finalize error on a cap stays an invalid-recording error."""

    def boom(*_args, **_kwargs):
        raise ValueError("corrupt recording state")

    monkeypatch.setattr(realtime_finalize, "_finalize_and_submit", boom)

    def factory(config: RealtimeConfig, **kwargs) -> RealtimeSession:
        return RealtimeSession(config, max_duration_s=1.0, **kwargs)

    manager = RealtimeSessionManager(session_factory=factory)
    monkeypatch.setattr(realtime_api, "realtime_session_manager", manager)
    fixture = sine_wave(sample_rate_hz=16_000, duration_s=1.2)

    with (
        TestClient(create_app()) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        websocket.send_json(
            {
                "type": "start",
                "config": RealtimeConfig(
                    sample_rate_hz=16_000,
                    enabled_metrics=("levels",),
                ).to_dict(),
            }
        )
        assert websocket.receive_json()["type"] == "started"
        websocket.send_bytes(fixture.samples.astype("<f4").tobytes())
        message = _receive_until(websocket, "error")

    assert message["error"]["code"] == "realtime_audio_invalid"
    assert "corrupt recording state" in message["error"]["message"]


def test_realtime_idle_timeout_finalizes_when_enough_audio(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """An idle timeout keeps the recording when it is long enough to analyze,
    and a start message that arrives after the idle interval still starts."""
    store = JobStore(tmp_path / "jobs")
    set_caps_after_first_frame(monkeypatch, idle_limit_s=0.05, wall_limit_s=5.0)
    fixture = sine_wave(sample_rate_hz=16_000, duration_s=1.1)

    with (
        TestClient(create_app(job_store=store, executor=AnalysisExecutor())) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        time.sleep(0.2)
        websocket.send_json(
            {
                "type": "start",
                "config": RealtimeConfig(
                    sample_rate_hz=16_000,
                    enabled_metrics=("levels",),
                ).to_dict(),
            }
        )
        assert websocket.receive_json()["type"] == "started"
        websocket.send_bytes(fixture.samples.astype("<f4").tobytes())
        stopped = _receive_until(websocket, "stopped")

    assert stopped["reason"] == "idle_timeout"
    job = store.get(stopped["job_id"])
    assert job is not None
    assert store.resolve_audio_path(job.id, job.audio_path) is not None


def test_realtime_wall_timeout_finalizes_when_enough_audio(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """The absolute (wall) cap finalizes a long-enough recording via the receive loop."""
    store = JobStore(tmp_path / "jobs")
    set_caps_after_first_frame(monkeypatch, idle_limit_s=5.0, wall_limit_s=0.2)
    fixture = sine_wave(sample_rate_hz=16_000, duration_s=1.1)

    with (
        TestClient(create_app(job_store=store, executor=AnalysisExecutor())) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        websocket.send_json(
            {
                "type": "start",
                "config": RealtimeConfig(
                    sample_rate_hz=16_000,
                    enabled_metrics=("levels",),
                ).to_dict(),
            }
        )
        assert websocket.receive_json()["type"] == "started"
        websocket.send_bytes(fixture.samples.astype("<f4").tobytes())
        stopped = _receive_until(websocket, "stopped")

    assert stopped["reason"] == "duration_cap"
    job = store.get(stopped["job_id"])
    assert job is not None
    assert store.resolve_audio_path(job.id, job.audio_path) is not None


def test_slow_disk_writes_do_not_truncate_the_finalized_wav(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A slow recorder disk write must not block live feedback and must still
    land every captured frame in the finalized WAV (M13).

    Persistence rides an ordered background writer, so the receive loop feeds
    the analyzer without waiting on disk; finalize flushes the writer before
    reading the WAV, so a stalled disk truncates nothing.
    """
    import time as _time

    from vocal_analyzer.realtime.recorder import PcmRecorder

    store = JobStore(tmp_path / 'jobs')

    original_append = PcmRecorder.append_samples

    def _slow_append(self, samples):
        _time.sleep(0.02)  # simulate a disk stall on every frame
        return original_append(self, samples)

    monkeypatch.setattr(PcmRecorder, "append_samples", _slow_append)

    # Six 0.2s frames = 1.2s total, comfortably past MIN_DURATION_SECONDS.
    frame = sine_wave(sample_rate_hz=16_000, duration_s=0.2)
    config = RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels",))

    with (
        TestClient(create_app(job_store=store, executor=AnalysisExecutor())) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        websocket.send_json({"type": "start", "config": config.to_dict()})
        assert websocket.receive_json()["type"] == "started"
        for _ in range(6):
            websocket.send_bytes(frame.samples.astype("<f4").tobytes())
        websocket.send_json({"type": "stop"})
        stopped = _receive_until(websocket, "stopped")

    job = store.get(stopped["job_id"])
    assert job is not None
    audio_path = store.resolve_audio_path(job.id, job.audio_path)
    assert audio_path is not None
    info = validate_audio(load_audio(audio_path), audio_path)
    # Every frame flushed: 6 x 0.2s captured, nothing dropped by the stall.
    assert info.duration_seconds == pytest.approx(1.2, abs=0.01)


def test_mid_stream_disk_failure_surfaces_audio_save_failed(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A background write failure mid-stream must surface as audio_save_failed
    (M13's 'don't silently drop the recording' contract), not vanish."""
    from vocal_analyzer.realtime.recorder import PcmRecorder

    store = JobStore(tmp_path / 'jobs')

    def _failing_append(self, samples):
        raise OSError("disk full")

    monkeypatch.setattr(PcmRecorder, "append_samples", _failing_append)

    frame = sine_wave(sample_rate_hz=16_000, duration_s=0.2)
    config = RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels",))

    with (
        TestClient(create_app(job_store=store, executor=AnalysisExecutor())) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        websocket.send_json({"type": "start", "config": config.to_dict()})
        assert websocket.receive_json()["type"] == "started"
        # The first submit seeds the writer, whose append fails in the
        # background; a LATER submit re-raises the stored error from the
        # receive loop. Stream a burst of frames without blocking on receives
        # (blocking would deadlock: no further submit ever happens and only the
        # 30s idle finalize would surface the error), yielding briefly between
        # sends so the writer task gets to run and record its failure. Sends
        # after the server errors and closes may raise; that means the error
        # frame is already queued, so stop sending and drain.
        with contextlib.suppress(Exception):
            for _ in range(20):
                websocket.send_bytes(frame.samples.astype("<f4").tobytes())
                time.sleep(0.02)
        message = _receive_until(websocket, "error")
        assert message["error"]["code"] == "audio_save_failed"


def test_finalize_flush_failure_surfaces_audio_save_failed(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A writer error still queued at stop must abort finalize with
    audio_save_failed instead of finalizing a truncated WAV."""
    from vocal_analyzer.realtime.recorder import PcmRecorder

    store = JobStore(tmp_path / 'jobs')

    original_append = PcmRecorder.append_samples
    failures = {"count": 0}

    def _fail_on_second(self, samples):
        failures["count"] += 1
        if failures["count"] >= 2:
            raise OSError("disk full")
        return original_append(self, samples)

    monkeypatch.setattr(PcmRecorder, "append_samples", _fail_on_second)

    frame = sine_wave(sample_rate_hz=16_000, duration_s=0.6)
    config = RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels",))

    with (
        TestClient(create_app(job_store=store, executor=AnalysisExecutor())) as client,
        client.websocket_connect("/api/v1/realtime/ws") as websocket,
    ):
        websocket.send_json({"type": "start", "config": config.to_dict()})
        assert websocket.receive_json()["type"] == "started"
        # Two frames then an immediate stop: the second write fails inside the
        # background writer, and flush_and_join at finalize must surface it.
        websocket.send_bytes(frame.samples.astype("<f4").tobytes())
        websocket.send_bytes(frame.samples.astype("<f4").tobytes())
        websocket.send_json({"type": "stop"})
        message = _receive_until(websocket, "error")

    assert message["error"]["code"] == "audio_save_failed"
