"""The Rust decimator reproduces the Python reference on the replay set.

Both compute the same 201-tap filter in float64 and round to float32, but NumPy's
convolution sums each output's products through BLAS in its own order. Each order lands
within gamma_201 * sum(|tap * x|) of the exact sum (Higham's bound for recursive
summation, gamma_n = n*u / (1 - n*u) with u = 2**-53), so the two differ by at most
2 * gamma_201 * sum(|taps|) * max(|x|); sum(|taps|) is 2.123 at 48 kHz and 2.156 at
44.1 kHz, bounded here by 2.2. That float64 difference can move the float32 result by one
step of its magnitude. The tolerance is the sum of the two terms. Measured on the replay
set on macOS arm64 (NumPy 2.4.4 on Accelerate): 200 of 916,160 samples differ, all
where the filter output cancels to below 1e-14, and the largest difference beyond one
float32 step is 6.8e-18 against a bound of 9.8e-14 at full scale.

Chunk boundaries and read-head positions must agree exactly, so every chunk yields the
same number of samples.
"""

from __future__ import annotations

import numpy as np
import pytest
import vocal_analyzer_core

from tests.test_rust_core.replay import (
    ReplayStream,
    python_decimate,
    replay_streams,
    rust_decimate,
)
from vocal_analyzer.realtime.resampling import StreamingDecimator

STREAMS = replay_streams()
UNIT_ROUNDOFF = 2.0**-53
GAMMA_201 = 201 * UNIT_ROUNDOFF / (1 - 201 * UNIT_ROUNDOFF)
TAPS_ABS_SUM_BOUND = 2.2


@pytest.mark.parametrize("stream", STREAMS, ids=[stream.name for stream in STREAMS])
def test_rust_decimator_matches_the_python_reference_to_rounding(
    stream: ReplayStream,
) -> None:
    python = python_decimate(stream)
    rust = rust_decimate(stream)

    assert [len(chunk) for chunk in rust] == [len(chunk) for chunk in python]
    expected = np.concatenate(python)
    actual = np.concatenate(rust)
    assert actual.dtype == np.float32
    float32_step = np.finfo(np.float32).eps * np.maximum(np.abs(actual), np.abs(expected))
    summation = 2 * GAMMA_201 * TAPS_ABS_SUM_BOUND * float(np.max(np.abs(stream.samples)))
    difference = np.abs(actual.astype(np.float64) - expected.astype(np.float64))
    assert np.all(difference <= float32_step + summation)


def test_a_source_at_the_target_rate_passes_through_like_the_reference() -> None:
    samples = np.array([0.1, -0.25, 0.5], dtype=np.float64)
    rust = vocal_analyzer_core.StreamingDecimator(source_rate_hz=16_000)
    python = StreamingDecimator(source_rate_hz=16_000)

    assert rust.is_identity and rust.output_rate_hz == 16_000
    assert rust.process(samples).tobytes() == python.process(samples).tobytes()


def test_a_two_dimensional_chunk_is_flattened_like_the_reference() -> None:
    samples = np.linspace(-0.5, 0.5, 960 * 2).reshape(2, 960)
    rust = vocal_analyzer_core.StreamingDecimator(source_rate_hz=48_000).process(samples)
    python = StreamingDecimator(source_rate_hz=48_000).process(samples)

    assert rust.shape == python.shape == (640,)


@pytest.mark.parametrize(
    ("source_rate_hz", "target_rate_hz", "num_taps", "message"),
    [
        (0, 16_000, 201, "sample rates must be positive"),
        (48_000, -1, 201, "sample rates must be positive"),
        (48_000, 16_000, 2, "num_taps must be at least 3"),
    ],
)
def test_invalid_configurations_raise_the_reference_errors(
    source_rate_hz: int, target_rate_hz: int, num_taps: int, message: str
) -> None:
    for decimator in (vocal_analyzer_core.StreamingDecimator, StreamingDecimator):
        with pytest.raises(ValueError, match=message):
            decimator(
                source_rate_hz=source_rate_hz, target_rate_hz=target_rate_hz, num_taps=num_taps
            )
