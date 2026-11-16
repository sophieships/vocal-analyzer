"""Frames and value series from the replay set for the foundation parity tests.

They reproduce what the live path hands the numeric helpers: windows that
``StreamingAnalyzer.accept_samples`` reads from its ring buffer at each frame position,
the 16 kHz stream the decimator produces, and the voiced pitch values the rolling
statistics summarise. The Python reference modules produce all of them.
"""

from __future__ import annotations

from collections.abc import Iterator
from functools import cache
from itertools import accumulate

import numpy as np

from tests.test_rust_core.replay import ReplayStream, python_decimate, replay_streams
from vocal_analyzer.realtime.analyzer import PITCH_WINDOW_S
from vocal_analyzer.realtime.pitch import estimate_f0
from vocal_analyzer.realtime.ring_buffer import FrameScheduler, MonoRingBuffer

PACKET_DURATION_S = 0.020
# StreamingAnalyzer's buffer: max(rolling_window_s, RESONANCE_WINDOW_S, 1.0).
ANALYZER_BUFFER_S = 2.0
DECIMATED_RATE_HZ = 16_000


@cache
def streams() -> tuple[ReplayStream, ...]:
    return tuple(replay_streams())


def _by_name(name: str) -> ReplayStream:
    return next(stream for stream in streams() if stream.name == name)


def chunk_timestamps(stream: ReplayStream) -> list[float]:
    """Each chunk's first-sample time, as the live hosts compute it."""
    starts = accumulate(stream.chunk_sizes[:-1], initial=0)
    return [start / stream.sample_rate_hz for start in starts]


def decimated(stream: ReplayStream) -> ReplayStream:
    """The 16 kHz stream the reference decimator yields, in its per-chunk sizes."""
    return _decimated(stream.name)


@cache
def _decimated(name: str) -> ReplayStream:
    stream = _by_name(name)
    chunks = python_decimate(stream)
    samples = np.concatenate(chunks).astype(np.float32)
    sizes = tuple(len(chunk) for chunk in chunks if len(chunk))
    return ReplayStream(f"{stream.name}-16k", samples, DECIMATED_RATE_HZ, sizes)


def analyzer_windows(
    stream: ReplayStream, durations: tuple[float, ...]
) -> Iterator[dict[float, np.ndarray]]:
    """Per frame position, the window of each duration ending at the frame's end."""
    buffer = MonoRingBuffer(sample_rate_hz=stream.sample_rate_hz, max_duration_s=ANALYZER_BUFFER_S)
    scheduler = FrameScheduler(
        sample_rate_hz=stream.sample_rate_hz, hop_duration_s=PACKET_DURATION_S
    )
    for chunk, timestamp_s in zip(stream.chunks(), chunk_timestamps(stream), strict=True):
        buffer.append(chunk, timestamp_s=timestamp_s)
        for position in scheduler.accept(len(chunk), timestamp_s=timestamp_s):
            end_sample = min(
                position.sample_index + scheduler.hop_samples, buffer.total_samples_written
            )
            yield {
                duration: buffer.window_ending_at(end_sample, duration) for duration in durations
            }


def pitch_values(stream: ReplayStream) -> tuple[float, ...]:
    """The voiced F0 values the reference pitch estimator reads from 80 ms windows."""
    return _pitch_values(stream.name)


@cache
def _pitch_values(name: str) -> tuple[float, ...]:
    stream = _by_name(name)
    values = []
    for windows in analyzer_windows(stream, (PITCH_WINDOW_S,)):
        estimate = estimate_f0(windows[PITCH_WINDOW_S], sample_rate_hz=stream.sample_rate_hz)
        if estimate.f0_hz is not None:
            values.append(estimate.f0_hz)
    return tuple(values)


def twenty_ms_streams() -> list[ReplayStream]:
    return [stream for stream in streams() if stream.name.endswith("-20ms")]
