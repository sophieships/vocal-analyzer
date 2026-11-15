"""The Rust decimator reproduces the Python reference on the replay set.

Both compute the same 201-tap filter in float64 and round to float32, but NumPy's
convolution sums each output's products through BLAS in its own order. Each order lands
within gamma_201 * sum(|tap * x|) of the exact sum (Higham's bound for recursive
summation, gamma_n = n*u / (1 - n*u) with u = 2**-53), so the two filter outputs differ by
at most 2 * gamma_201 * sum(|taps|) * max(|x|); sum(|taps|) is 2.123 at 48 kHz and 2.156
at 44.1 kHz, bounded here by 2.2. The linear interpolation that follows runs the same
operations on both, and its two roundings add 2 * gamma_2 * sum(|taps|) * max(|x|), so the
float64 results differ by at most r = 2 * gamma_203 * 2.2 * max(|x|).

The test takes the reference's float64 result before its cast (by running it with float32
mapped to float64) and requires each Rust sample to be a round-to-nearest float32 of some
value within r of it: between float32(v - r) and float32(v + r), since rounding is
monotone. Where that range holds one float32 value, Rust must produce it exactly. Measured
on the replay set on macOS arm64 (NumPy 2.4.4 on Accelerate): of 916,160 samples, 4,368
have more than one admissible value, and Rust differs from the reference on 200 of those,
all where the filter output cancels to below 2e-13, and on no other sample. Rounding the
output toward positive infinity instead of to nearest fails 36 of the 40 streams.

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
from vocal_analyzer.realtime import resampling
from vocal_analyzer.realtime.resampling import StreamingDecimator

STREAMS = replay_streams()
UNIT_ROUNDOFF = 2.0**-53
GAMMA_203 = 203 * UNIT_ROUNDOFF / (1 - 203 * UNIT_ROUNDOFF)
TAPS_ABS_SUM_BOUND = 2.2


class _NumpyWithoutFloat32:
    """NumPy with float32 standing for float64, so the reference returns its float64 result."""

    float32 = np.float64

    def __getattr__(self, name: str) -> object:
        return getattr(np, name)


def python_decimate_unrounded(
    stream: ReplayStream, monkeypatch: pytest.MonkeyPatch
) -> list[np.ndarray]:
    with monkeypatch.context() as patch:
        patch.setattr(resampling, "np", _NumpyWithoutFloat32())
        return python_decimate(stream)


@pytest.mark.parametrize("stream", STREAMS, ids=[stream.name for stream in STREAMS])
def test_rust_decimator_matches_the_python_reference_to_rounding(
    stream: ReplayStream, monkeypatch: pytest.MonkeyPatch
) -> None:
    python = python_decimate(stream)
    unrounded = python_decimate_unrounded(stream, monkeypatch)
    rust = rust_decimate(stream)

    assert [len(chunk) for chunk in rust] == [len(chunk) for chunk in python]
    expected = np.concatenate(python)
    reference = np.concatenate(unrounded)
    actual = np.concatenate(rust)
    assert actual.dtype == np.float32
    assert reference.dtype == np.float64
    assert reference.astype(np.float32).tobytes() == expected.tobytes()
    radius = 2 * GAMMA_203 * TAPS_ABS_SUM_BOUND * float(np.max(np.abs(stream.samples)))
    lowest = (reference - radius).astype(np.float32)
    highest = (reference + radius).astype(np.float32)
    assert np.all((lowest <= actual) & (actual <= highest))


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
