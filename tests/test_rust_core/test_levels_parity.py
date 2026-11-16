"""The Rust level metrics reproduce ``realtime/levels.py`` on every replay packet.

Inputs: the 20 ms frame ``StreamingAnalyzer.accept_samples`` reads for each packet from
its float32 ring buffer, on all 40 replay streams in their 20 ms and awkward chunkings.

Exact: ``sample_count``; ``rms`` (float32 squares are exact in float64 and ``np.mean``
sums them pairwise, as ``numeric::mean`` does); ``peak`` (a float32 maximum);
``clipping_fraction`` (a count over the length, compared in float32 as NumPy 2 compares a
float32 array with a Python float); ``is_silence`` and which dBFS fields are None, since
they follow from the exact ``rms`` and ``peak``.

To rounding: ``rms_dbfs`` and ``peak_dbfs`` are ``20 * log10(x)``, with ``log10`` from
``libm`` in the port and from the platform in Python's ``math``. Each is within one ulp
of the true logarithm, so they differ by at most 2 ulp(log10 x); the product by 20 then
rounds once on each side. Tolerance: 20 * 2 * ulp(log10 x) + ulp(dBFS). The -120 dBFS
floor is a threshold; a tie would be a value within that tolerance of -120, and the
replay set has none (asserted). Measured on macOS arm64 over the 2,864 replay packets
(200 of them with clipped samples): 7 of 2,752 rms_dbfs values differ, the largest by
1.8e-15 dB, and 3 of 2,756 peak_dbfs values, the largest by 7.1e-15 dB.
"""

from __future__ import annotations

import math

import numpy as np
import pytest
import vocal_analyzer_core

from tests.test_rust_core.foundation_frames import PACKET_DURATION_S, analyzer_windows
from tests.test_rust_core.replay import ReplayStream, replay_streams
from vocal_analyzer.realtime.levels import (
    DBFS_FLOOR_DB,
    amplitude_to_dbfs,
    compute_level_metrics,
)

STREAMS = replay_streams()
EXACT_FIELDS = ("sample_count", "rms", "peak", "clipping_fraction", "is_silence")


def _dbfs_tolerance(amplitude: float, dbfs: float) -> float:
    return 20 * 2 * math.ulp(math.log10(amplitude)) + math.ulp(dbfs)


def _assert_dbfs_close(actual: float | None, expected: float | None, amplitude: float) -> None:
    assert (actual is None) == (expected is None)
    if expected is None or actual is None:
        return
    tolerance = _dbfs_tolerance(amplitude, expected)
    assert abs(actual - expected) <= tolerance
    # No replay value sits within the tolerance of the floor, where the clamp could flip.
    assert expected == DBFS_FLOOR_DB or abs(expected - DBFS_FLOOR_DB) > tolerance


def _assert_levels_match(frame: np.ndarray, **thresholds: float) -> None:
    expected = compute_level_metrics(frame, **thresholds)
    actual = vocal_analyzer_core.compute_level_metrics(frame, **thresholds)
    for field in EXACT_FIELDS:
        assert getattr(actual, field) == getattr(expected, field), field
    _assert_dbfs_close(actual.rms_dbfs, expected.rms_dbfs, expected.rms)
    _assert_dbfs_close(actual.peak_dbfs, expected.peak_dbfs, expected.peak)


@pytest.mark.parametrize("stream", STREAMS, ids=[stream.name for stream in STREAMS])
def test_level_metrics_match_the_reference_on_every_packet(stream: ReplayStream) -> None:
    packets = 0
    for windows in analyzer_windows(stream, (PACKET_DURATION_S,)):
        _assert_levels_match(windows[PACKET_DURATION_S])
        packets += 1
    assert packets > 0


def test_clipping_compares_in_float32_like_numpy() -> None:
    # float32(0.7) is below 0.7, yet NumPy 2 counts it as clipped at threshold 0.7.
    frame = np.array([0.7, 0.1, -0.7, 0.69], dtype=np.float32)
    assert compute_level_metrics(frame, clipping_threshold=0.7).clipping_fraction == 0.5
    _assert_levels_match(frame, clipping_threshold=0.7)


@pytest.mark.parametrize(
    "frame",
    [
        np.array([], dtype=np.float32),
        np.zeros(320, dtype=np.float32),
        np.full(320, 1e-5, dtype=np.float32),
        np.array([1.0, -1.0, 0.999, -0.5], dtype=np.float32),
        np.array([1e-7, 0.0], dtype=np.float32),
        np.array([0.1, 0.2, 0.3], dtype=np.float64),  # cast to float32 like the reference
    ],
)
def test_edge_frames_match_the_reference(frame: np.ndarray) -> None:
    _assert_levels_match(frame)


def test_amplitude_to_dbfs_matches_the_reference_at_the_floor() -> None:
    for value in (0.0, -1.0, 1e-7, 1e-6, 1e-6 * (1 + 2**-52), 0.5, 1.0):
        expected = amplitude_to_dbfs(value)
        actual = vocal_analyzer_core.amplitude_to_dbfs(value)
        assert (actual is None) == (expected is None)
        if expected is not None and actual is not None:
            assert abs(actual - expected) <= _dbfs_tolerance(value, expected)


@pytest.mark.parametrize(
    ("samples", "thresholds", "message"),
    [
        ([0.1], {"silence_rms": -1.0}, "silence_rms must be non-negative"),
        ([0.1], {"clipping_threshold": 0.0}, r"clipping_threshold must be in \(0, 1\]"),
        ([[0.1]], {"clipping_threshold": 2.0}, r"clipping_threshold must be in \(0, 1\]"),
        ([[0.1, 0.2]], {}, "samples must be a mono 1-D array"),
        ([0.1, float("nan")], {}, "samples must be finite"),
        ([0.1, 1e39], {}, "samples must be finite"),  # overflows float32 to inf
    ],
)
def test_invalid_input_raises_the_reference_errors(
    samples: list[float], thresholds: dict[str, float], message: str
) -> None:
    for compute in (compute_level_metrics, vocal_analyzer_core.compute_level_metrics):
        with pytest.raises(ValueError, match=message), np.errstate(over="ignore"):
            compute(np.asarray(samples), **thresholds)
