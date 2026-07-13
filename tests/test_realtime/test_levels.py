"""Tests for realtime level and clipping helpers."""

import time

import numpy as np
import pytest

from tests.helpers.streaming_audio import clipped_sine, silence, sine_wave
from vocal_analyzer.realtime.levels import (
    NoiseFloorTracker,
    amplitude_to_dbfs,
    compute_level_metrics,
)


def test_silence_returns_explicit_silence_state() -> None:
    fixture = silence(sample_rate_hz=16_000, duration_s=0.02)

    metrics = compute_level_metrics(fixture.samples)

    assert metrics.is_silence is True
    assert metrics.rms == 0.0
    assert metrics.peak == 0.0
    assert metrics.rms_dbfs is None
    assert metrics.peak_dbfs is None


def test_sine_level_metrics_are_finite() -> None:
    fixture = sine_wave(sample_rate_hz=16_000, duration_s=0.02, amplitude=0.5)

    metrics = compute_level_metrics(fixture.samples)

    assert metrics.is_silence is False
    assert metrics.rms == pytest.approx(0.3535, rel=0.02)
    assert metrics.peak == pytest.approx(0.5)
    assert metrics.rms_dbfs == pytest.approx(-9.03, abs=0.2)
    assert metrics.peak_dbfs == pytest.approx(-6.02, abs=0.05)
    assert metrics.clipping_fraction == 0.0


def test_clipped_input_is_detected() -> None:
    fixture = clipped_sine(sample_rate_hz=16_000, duration_s=0.04)

    metrics = compute_level_metrics(fixture.samples)

    assert metrics.clipping_fraction > 0.0
    assert metrics.peak == pytest.approx(1.0)


def test_noise_floor_tracker_updates_only_on_silence() -> None:
    tracker = NoiseFloorTracker(alpha=0.5)
    quiet = compute_level_metrics(np.full(320, 5e-5, dtype=np.float32))
    loud = compute_level_metrics(np.full(320, 0.1, dtype=np.float32))

    first_floor = tracker.update(quiet)
    second_floor = tracker.update(loud)

    assert first_floor is not None
    assert second_floor == first_floor
    assert tracker.noise_rms == pytest.approx(5e-5)


def test_amplitude_to_dbfs_handles_zero_as_unavailable() -> None:
    assert amplitude_to_dbfs(0.0) is None
    assert amplitude_to_dbfs(1.0) == pytest.approx(0.0)


def test_level_metrics_runtime_is_tiny_for_20ms_frames() -> None:
    fixture = sine_wave(sample_rate_hz=48_000, duration_s=0.02)

    timings = []
    for _ in range(100):
        start = time.perf_counter()
        compute_level_metrics(fixture.samples)
        timings.append((time.perf_counter() - start) * 1000)

    # Load-robust regression guard; see tests/test_realtime/test_pitch.py. Under
    # the oversubscribed parallel suite (-n auto) the p95 is dominated by
    # scheduler preemption (this bound flaked at 1.37 ms under load) rather than
    # our code, so we assert the minimum uncontended cost (~0.014 ms floor)
    # against the 20 ms frame budget; a real regression trips the 1 ms bound.
    assert min(timings) < 1.0
