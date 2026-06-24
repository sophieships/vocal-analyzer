"""Tests for realtime ring buffer and frame scheduler."""

import numpy as np
import pytest

from tests.helpers.streaming_audio import awkward_chunks, chunk_20ms, sine_wave
from vocal_analyzer.realtime.ring_buffer import FrameScheduler, MonoRingBuffer


def test_ring_buffer_returns_latest_samples_in_order() -> None:
    buffer = MonoRingBuffer(sample_rate_hz=10, max_duration_s=1.0)

    buffer.append(np.arange(6, dtype=np.float32), timestamp_s=0.0)
    buffer.append(np.arange(6, 12, dtype=np.float32), timestamp_s=0.6)

    np.testing.assert_array_equal(buffer.latest_samples(10), np.arange(2, 12, dtype=np.float32))
    np.testing.assert_array_equal(buffer.latest(0.3), np.array([9, 10, 11], dtype=np.float32))
    assert buffer.total_samples_written == 12
    assert buffer.duration_s == pytest.approx(1.0)


def test_ring_buffer_keeps_tail_when_single_append_overflows() -> None:
    buffer = MonoRingBuffer(sample_rate_hz=10, max_duration_s=0.5)

    buffer.append(np.arange(12, dtype=np.float32), timestamp_s=0.0)

    np.testing.assert_array_equal(buffer.latest_samples(99), np.arange(7, 12, dtype=np.float32))
    assert buffer.size == 5
    assert buffer.total_samples_written == 12


def test_ring_buffer_stays_chronological_across_many_wraps() -> None:
    # Capacity 7, fed 4 samples at a time: the write cursor laps the physical
    # buffer several times, so this exercises repeated wrap-around beyond the
    # single-overflow and latest-sample cases above.
    buffer = MonoRingBuffer(sample_rate_hz=7, max_duration_s=1.0)
    assert buffer.capacity_samples == 7

    written = 0
    for index in range(6):  # 24 samples total: laps the 7-sample buffer 3x
        buffer.append(
            np.arange(written, written + 4, dtype=np.float32),
            timestamp_s=index * (4 / 7),
        )
        written += 4

    assert buffer.total_samples_written == 24
    assert buffer.size == 7
    np.testing.assert_array_equal(
        buffer.latest_samples(7),
        np.arange(17, 24, dtype=np.float32),
    )
    np.testing.assert_array_equal(
        buffer.window_ending_at(buffer.total_samples_written, 1.0),
        np.arange(17, 24, dtype=np.float32),
    )


def test_ring_buffer_latest_window_spans_seam_after_many_wraps() -> None:
    # Capacity 5, fed 3 at a time so the live region straddles the physical
    # wrap seam (the concatenate branch of latest_samples) after several laps.
    buffer = MonoRingBuffer(sample_rate_hz=5, max_duration_s=1.0)
    assert buffer.capacity_samples == 5

    written = 0
    for index in range(7):  # 21 samples: laps the 5-sample buffer 4x
        buffer.append(
            np.arange(written, written + 3, dtype=np.float32),
            timestamp_s=index * (3 / 5),
        )
        written += 3

    np.testing.assert_array_equal(
        buffer.latest_samples(4),
        np.arange(17, 21, dtype=np.float32),
    )


def test_ring_buffer_returns_window_ending_at_absolute_sample() -> None:
    buffer = MonoRingBuffer(sample_rate_hz=10, max_duration_s=1.0)

    buffer.append(np.arange(6, dtype=np.float32), timestamp_s=0.0)
    buffer.append(np.arange(6, 12, dtype=np.float32), timestamp_s=0.6)

    np.testing.assert_array_equal(
        buffer.window_ending_at(7, 0.3),
        np.array([4, 5, 6], dtype=np.float32),
    )
    np.testing.assert_array_equal(
        buffer.window_ending_at(12, 0.5),
        np.array([7, 8, 9, 10, 11], dtype=np.float32),
    )
    np.testing.assert_array_equal(
        buffer.window_ending_at(2, 0.5),
        np.array([], dtype=np.float32),
    )


def test_ring_buffer_rejects_bad_input() -> None:
    buffer = MonoRingBuffer(sample_rate_hz=16_000, max_duration_s=1.0)

    with pytest.raises(ValueError, match="mono"):
        buffer.append(np.zeros((2, 10), dtype=np.float32), timestamp_s=0.0)
    with pytest.raises(ValueError, match="finite"):
        buffer.append(np.array([0.0, np.nan], dtype=np.float32), timestamp_s=0.0)
    buffer.append(np.zeros(10, dtype=np.float32), timestamp_s=0.1)
    with pytest.raises(ValueError, match="monotonic"):
        buffer.append(np.zeros(10, dtype=np.float32), timestamp_s=0.05)
    with pytest.raises(ValueError, match="sample_index"):
        buffer.window_ending_at(True, 0.1)


def test_frame_scheduler_emits_exact_20ms_positions() -> None:
    fixture = sine_wave(sample_rate_hz=16_000, duration_s=0.1)
    scheduler = FrameScheduler(sample_rate_hz=fixture.sample_rate_hz)
    frames = []
    for chunk in chunk_20ms(fixture.samples, fixture.sample_rate_hz):
        frames.extend(
            scheduler.accept(
                len(chunk),
                timestamp_s=scheduler.samples_seen / fixture.sample_rate_hz,
            )
        )

    assert [frame.packet_index for frame in frames] == list(range(5))
    assert [frame.sample_index for frame in frames] == [0, 320, 640, 960, 1280]
    assert [frame.timestamp_s for frame in frames] == [0.0, 0.02, 0.04, 0.06, 0.08]


def test_frame_scheduler_handles_awkward_packet_boundaries() -> None:
    fixture = sine_wave(sample_rate_hz=48_000, duration_s=0.105)
    scheduler = FrameScheduler(sample_rate_hz=fixture.sample_rate_hz)
    frames = []
    for chunk in awkward_chunks(fixture.samples, fixture.sample_rate_hz):
        frames.extend(
            scheduler.accept(
                len(chunk),
                timestamp_s=scheduler.samples_seen / fixture.sample_rate_hz,
            )
        )

    assert [frame.sample_index for frame in frames] == [0, 960, 1920, 2880, 3840, 4800]
    assert frames[-1].timestamp_s == pytest.approx(0.1)


def test_frame_scheduler_rejects_non_monotonic_timestamps() -> None:
    scheduler = FrameScheduler(sample_rate_hz=16_000)

    scheduler.accept(320, timestamp_s=0.020)

    with pytest.raises(ValueError, match="monotonic"):
        scheduler.accept(320, timestamp_s=0.010)
