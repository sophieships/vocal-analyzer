"""The Rust ring buffer and frame scheduler reproduce ``realtime/ring_buffer.py`` exactly.

Both store float32 and copy samples without arithmetic, and every count derived from a
duration is Python's ``round()``, so every output is compared bit for bit: after each
chunk the buffer's size, total, duration and latest 0.5 s; each scheduled position's
packet index, sample index and timestamp (``timestamp + offset / rate``, one float64
division and one add on both sides); and at each position the windows the live path
reads. Streams: all 40 replay streams with the analyzer's buffer (2 s) and 20 ms hop,
read at the packet, sibilant, pitch, quality and resonance window lengths; and the 40
decimated 16 kHz streams with the resonance accumulator's buffer (1 s) and 30 ms frame.
Measured on macOS arm64: every compared value is identical, over 2,886 chunks and 2,864
positions (five windows each) on the analyzer streams and 2,886 chunks and 2,864
positions on the 16 kHz streams.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np
import pytest
import vocal_analyzer_core

from tests.test_rust_core.foundation_frames import (
    ANALYZER_BUFFER_S,
    PACKET_DURATION_S,
    chunk_timestamps,
    decimated,
)
from tests.test_rust_core.replay import ReplayStream, replay_streams
from vocal_analyzer.realtime.analyzer import (
    PITCH_WINDOW_S,
    QUALITY_WINDOW_S,
    RESONANCE_WINDOW_S,
    SIBILANT_FRAME_S,
)
from vocal_analyzer.realtime.resonance import FRAME_DURATION_S, HOP_DURATION_S
from vocal_analyzer.realtime.ring_buffer import FrameScheduler, MonoRingBuffer

STREAMS = replay_streams()
ANALYZER_WINDOWS = (
    PACKET_DURATION_S,
    SIBILANT_FRAME_S,
    PITCH_WINDOW_S,
    QUALITY_WINDOW_S,
    RESONANCE_WINDOW_S,
)
# StreamingResonanceAccumulator: max(window_duration_s, FRAME_DURATION_S, 1.0).
RESONANCE_BUFFER_S = 1.0


def _positions(frames: list) -> list[tuple[int, int, bytes]]:
    return [
        (frame.packet_index, frame.sample_index, np.float64(frame.timestamp_s).tobytes())
        for frame in frames
    ]


def _assert_streams_match(
    stream: ReplayStream, *, buffer_s: float, hop_s: float, windows: tuple[float, ...]
) -> int:
    """Drive both implementations through ``stream``; return the positions compared."""
    rate = stream.sample_rate_hz
    python_buffer = MonoRingBuffer(sample_rate_hz=rate, max_duration_s=buffer_s)
    rust_buffer = vocal_analyzer_core.MonoRingBuffer(sample_rate_hz=rate, max_duration_s=buffer_s)
    python_scheduler = FrameScheduler(sample_rate_hz=rate, hop_duration_s=hop_s)
    rust_scheduler = vocal_analyzer_core.FrameScheduler(sample_rate_hz=rate, hop_duration_s=hop_s)
    assert rust_buffer.capacity_samples == python_buffer.capacity_samples
    assert rust_scheduler.hop_samples == python_scheduler.hop_samples
    compared = 0
    for chunk, timestamp_s in zip(stream.chunks(), chunk_timestamps(stream), strict=True):
        python_buffer.append(chunk, timestamp_s=timestamp_s)
        rust_buffer.append(chunk, timestamp_s=timestamp_s)
        assert rust_buffer.size == python_buffer.size
        assert rust_buffer.total_samples_written == python_buffer.total_samples_written
        assert rust_buffer.duration_s == python_buffer.duration_s
        expected_latest = python_buffer.latest(0.5)
        assert rust_buffer.latest(0.5).tobytes() == expected_latest.tobytes()

        python_frames = python_scheduler.accept(len(chunk), timestamp_s=timestamp_s)
        rust_frames = rust_scheduler.accept(len(chunk), timestamp_s=timestamp_s)
        assert _positions(rust_frames) == _positions(python_frames)
        assert rust_scheduler.samples_seen == python_scheduler.samples_seen
        for position in python_frames:
            end_sample = min(
                position.sample_index + python_scheduler.hop_samples,
                python_buffer.total_samples_written,
            )
            for duration in windows:
                expected = python_buffer.window_ending_at(end_sample, duration)
                actual = rust_buffer.window_ending_at(end_sample, duration)
                assert actual.dtype == np.float32
                assert actual.tobytes() == expected.tobytes()
            compared += 1
    return compared


@pytest.mark.parametrize("stream", STREAMS, ids=[stream.name for stream in STREAMS])
def test_analyzer_buffer_and_scheduler_match_exactly(stream: ReplayStream) -> None:
    compared = _assert_streams_match(
        stream, buffer_s=ANALYZER_BUFFER_S, hop_s=PACKET_DURATION_S, windows=ANALYZER_WINDOWS
    )
    assert compared > 0


DECIMATED = [decimated(stream) for stream in STREAMS]


@pytest.mark.parametrize("stream", DECIMATED, ids=[stream.name for stream in DECIMATED])
def test_resonance_buffer_and_scheduler_match_exactly_at_16_khz(stream: ReplayStream) -> None:
    compared = _assert_streams_match(
        stream, buffer_s=RESONANCE_BUFFER_S, hop_s=HOP_DURATION_S, windows=(FRAME_DURATION_S,)
    )
    assert compared > 0


def test_a_chunk_longer_than_the_buffer_keeps_its_tail_like_the_reference() -> None:
    samples = np.arange(25, dtype=np.float32)
    for buffer_type in (MonoRingBuffer, vocal_analyzer_core.MonoRingBuffer):
        buffer = buffer_type(sample_rate_hz=10, max_duration_s=1.0)
        buffer.append(samples[:7], timestamp_s=0.0)
        buffer.append(samples[7:], timestamp_s=0.7)
        assert buffer.latest_samples(4).tolist() == [21.0, 22.0, 23.0, 24.0]
        assert buffer.window_ending_at(12, 0.3).tolist() == []
        assert buffer.window_ending_at(17, 0.3).tolist() == [15.0, 16.0]


def test_durations_round_half_to_even_like_the_reference() -> None:
    # 44.1 kHz * 25 ms is 1102.5 in float64 and 100 Hz * 25 ms is 2.5: ties, to even.
    for buffer_type in (MonoRingBuffer, vocal_analyzer_core.MonoRingBuffer):
        buffer = buffer_type(sample_rate_hz=44_100, max_duration_s=0.025)
        assert buffer.capacity_samples == 1102
    for scheduler_type in (FrameScheduler, vocal_analyzer_core.FrameScheduler):
        assert scheduler_type(sample_rate_hz=100, hop_duration_s=0.025).hop_samples == 2


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (lambda b: b.append([0.1], timestamp_s=-1.0), "timestamp_s must be finite"),
        (lambda b: b.append([0.1], timestamp_s=float("inf")), "timestamp_s must be finite"),
        (lambda b: b.append([0.1], timestamp_s=0.5), "timestamp_s must be monotonic"),
        (lambda b: b.append([[0.1]], timestamp_s=2.0), "samples must be a mono 1-D array"),
        (lambda b: b.append([float("nan")], timestamp_s=2.0), "samples must be finite"),
        (lambda b: b.latest(0.0), "duration_s must be positive"),
        (lambda b: b.window_ending_at(True, 0.1), "sample_index must be an integer"),
        (lambda b: b.window_ending_at(1.0, 0.1), "sample_index must be an integer"),
        (lambda b: b.window_ending_at(-1, 0.1), "sample_index must be non-negative"),
        (lambda b: b.window_ending_at(1, -0.1), "duration_s must be positive"),
        (lambda b: b.latest_samples(-1), "sample_count must be non-negative"),
    ],
)
def test_buffer_errors_match_the_reference(call: Callable[[Any], object], message: str) -> None:
    for buffer_type in (MonoRingBuffer, vocal_analyzer_core.MonoRingBuffer):
        buffer = buffer_type(sample_rate_hz=10, max_duration_s=1.0)
        buffer.append(np.zeros(1, dtype=np.float32), timestamp_s=1.0)
        with pytest.raises(ValueError, match=message):
            call(buffer)


@pytest.mark.parametrize(
    ("sample_count", "timestamp_s", "message"),
    [
        (-1, 1.0, "sample_count must be non-negative"),
        (1, float("nan"), "timestamp_s must be finite"),
        (1, 0.5, "timestamp_s must be monotonic"),
    ],
)
def test_scheduler_errors_match_the_reference(
    sample_count: int, timestamp_s: float, message: str
) -> None:
    for scheduler_type in (FrameScheduler, vocal_analyzer_core.FrameScheduler):
        scheduler = scheduler_type(sample_rate_hz=10)
        scheduler.accept(0, timestamp_s=1.0)
        with pytest.raises(ValueError, match=message):
            scheduler.accept(sample_count, timestamp_s=timestamp_s)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"sample_rate_hz": 0, "max_duration_s": 1.0}, "sample_rate_hz must be positive"),
        ({"sample_rate_hz": 10, "max_duration_s": 0.0}, "max_duration_s must be positive"),
    ],
)
def test_invalid_buffers_raise_the_reference_errors(kwargs: dict[str, Any], message: str) -> None:
    for buffer_type in (MonoRingBuffer, vocal_analyzer_core.MonoRingBuffer):
        with pytest.raises(ValueError, match=message):
            buffer_type(**kwargs)
