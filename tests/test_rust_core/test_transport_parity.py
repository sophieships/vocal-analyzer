"""The core's PCM decoding and status reasons reproduce ``realtime/transport.py``.

The mono half of ``decode_pcm_frame`` is compared bit for bit with the core's
``decode_float32_pcm``, as float32 sample patterns: the mono
path copies the samples, and the stereo downmix is NumPy's float32 mean of two channels,
one float32 addition and an exact halving, so no rounding can differ. The inputs are
random float32 values over the full range (sums that overflow to infinity included),
signed zeros, subnormals and a real stream; the errors are compared with the reference's
messages. A frame may be any C-contiguous byte buffer, as ``np.frombuffer`` reads it:
``bytes``, ``bytearray`` or a ``memoryview``. ``status_reasons`` is a decision on integers
and strings, compared exactly, tuple for tuple.
"""

from __future__ import annotations

import re
from typing import Any

import numpy as np
import pytest
import vocal_analyzer_core

from tests.test_rust_core.replay import replay_streams
from vocal_analyzer.realtime.transport import decode_pcm_frame, status_reasons


def _frames() -> list[bytes]:
    rng = np.random.default_rng(1470)
    wide = rng.uniform(-3.4e38, 3.4e38, size=4_000).astype(np.float32)
    speech = replay_streams()[0].samples[:9_600]
    special = np.array(
        [0.0, -0.0, -0.0, -0.0, 1e-45, -1e-45, 1e-38, 1.0, 0.999, -1.0, 3.4e38, 3.4e38],
        dtype=np.float32,
    )
    small = rng.normal(0.0, 0.1, size=4_000).astype(np.float32)
    return [array.astype("<f4").tobytes() for array in (wide, speech, special, small)]


@pytest.mark.parametrize("channel_count", [1, 2])
@pytest.mark.parametrize("index", range(4))
@pytest.mark.parametrize("buffer", [bytes, bytearray, memoryview])
def test_decoded_samples_are_bit_identical(
    channel_count: int, index: int, buffer: type[Any]
) -> None:
    frame = buffer(_frames()[index])
    with np.errstate(over="ignore"):
        _, expected = decode_pcm_frame(frame, channel_count=channel_count)
    actual = vocal_analyzer_core.decode_float32_pcm(frame, channel_count=channel_count)
    assert actual.dtype == np.float32
    assert actual.view(np.uint32).tolist() == expected.view(np.uint32).tolist()


@pytest.mark.parametrize(
    ("frame", "channel_count", "message"),
    [
        (b"", 1, "not be empty"),
        (b"\x00\x00\x00", 1, "float32 PCM"),
        (np.array([0.5, np.nan], dtype="<f4").tobytes(), 1, "finite"),
        (np.array([np.inf, 0.0], dtype="<f4").tobytes(), 2, "finite"),
        (np.array([0.1, 0.2, 0.3], dtype="<f4").tobytes(), 2, "channel_count"),
    ],
)
def test_invalid_frames_raise_the_reference_message(
    frame: bytes, channel_count: int, message: str
) -> None:
    frame = memoryview(frame)
    with pytest.raises(ValueError, match=message) as expected:
        decode_pcm_frame(frame, channel_count=channel_count)
    with pytest.raises(ValueError, match=f"^{re.escape(str(expected.value))}$"):
        vocal_analyzer_core.decode_float32_pcm(frame, channel_count=channel_count)


def test_a_non_contiguous_view_raises_the_reference_error() -> None:
    frame = memoryview(np.zeros(8, dtype="<f4").tobytes())[::2]
    with pytest.raises(BufferError) as expected:
        decode_pcm_frame(frame, channel_count=1)
    with pytest.raises(BufferError, match=f"^{expected.value}$"):
        vocal_analyzer_core.decode_float32_pcm(frame, channel_count=1)


@pytest.mark.parametrize(
    "existing",
    [(), ("live_preview",), ("queue_backpressure",), ("dropped_packets", "queue_backpressure")],
)
@pytest.mark.parametrize("queue_depth", [-1, 0, 1, 7])
@pytest.mark.parametrize("dropped_packets", [-3, 0, 2])
def test_status_reasons_match(
    existing: tuple[Any, ...], queue_depth: int, dropped_packets: int
) -> None:
    expected = status_reasons(existing, queue_depth=queue_depth, dropped_packets=dropped_packets)
    actual = vocal_analyzer_core.status_reasons(
        existing, queue_depth=queue_depth, dropped_packets=dropped_packets
    )
    assert actual == expected
