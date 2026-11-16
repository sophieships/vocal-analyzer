"""The replay set the Rust core is compared on.

Synthetic and recorded streams at the two microphone rates the live path sees, as the
float32 samples the capture worklet sends, split into 20 ms chunks and into awkward
chunks. The samples are committed data (``INPUTS``, written by ``fixture_signals.py``),
so every host feeds the same bits.

- ``replay_streams``: the 40 replay streams, eight synthetic signals and the first 4 s
  of two 16 kHz recordings, upsampled, at each rate, in both chunkings;
- ``octave_streams``: the 8 octave-scenario streams, in 20 ms chunks;
- ``sibilant_streams``: jfk.wav in full at each rate, in 20 ms chunks;
- ``live_streams``: all 50, in that order.
"""

from __future__ import annotations

import hashlib
import io
import lzma
from collections.abc import Callable
from functools import cache
from itertools import accumulate, pairwise
from pathlib import Path
from typing import NamedTuple

import numpy as np
import vocal_analyzer_core

from tests.helpers import streaming_audio as audio
from vocal_analyzer.realtime.resampling import StreamingDecimator

REPO = Path(__file__).resolve().parents[2]
INPUTS = REPO / "tests/fixtures/rust_core/replay_inputs.npz.xz"
MICROPHONE_RATES = (48_000, 44_100)
REPLAY_SIGNALS = (
    *("sine-220", "clipped-sine", "vowel-180", "vowel-260", "noise", "fricative"),
    *("alternating", "silence", "cmu-slt-a0001", "jfk"),
)
OCTAVE_SIGNALS = ("dominant-h2", "octave-jump", "noisy-octave-jump-0", "noisy-octave-jump-616")


class ReplayStream(NamedTuple):
    name: str
    samples: np.ndarray
    sample_rate_hz: int
    chunk_sizes: tuple[int, ...]

    def chunks(self) -> list[np.ndarray]:
        bounds = np.cumsum((0, *self.chunk_sizes))
        return [self.samples[start:end] for start, end in pairwise(bounds)]


@cache
def committed_inputs() -> dict[str, np.ndarray]:
    """Every committed input signal, float32, by name."""
    with np.load(io.BytesIO(lzma.decompress(INPUTS.read_bytes())), allow_pickle=False) as file:
        return {name: file[name] for name in file.files}


def input_sha256(samples: np.ndarray, chunk_sizes: tuple[int, ...] = ()) -> str:
    """SHA-256 of the little-endian float32 samples, then the chunk sizes as int64."""
    digest = hashlib.sha256(np.asarray(samples, dtype="<f4").tobytes())
    digest.update(np.asarray(chunk_sizes, dtype="<i8").tobytes())
    return digest.hexdigest()


CHUNKINGS: dict[str, Callable[[np.ndarray, int], list[np.ndarray]]] = {
    "20ms": audio.chunk_20ms,
    "awkward": audio.awkward_chunks,
}


def _stream(signal: str, rate: int, chunking: str) -> ReplayStream:
    samples = committed_inputs()[f"{signal}-{rate}"]
    sizes = tuple(len(chunk) for chunk in CHUNKINGS[chunking](samples, rate))
    return ReplayStream(f"{signal}-{rate}-{chunking}", samples, rate, sizes)


def replay_streams() -> list[ReplayStream]:
    return [
        _stream(signal, rate, chunking)
        for rate in MICROPHONE_RATES
        for signal in REPLAY_SIGNALS
        for chunking in CHUNKINGS
    ]


def octave_streams() -> list[ReplayStream]:
    return [_stream(signal, rate, "20ms") for rate in MICROPHONE_RATES for signal in OCTAVE_SIGNALS]


def sibilant_streams() -> list[ReplayStream]:
    return [_stream("jfk-full", rate, "20ms") for rate in MICROPHONE_RATES]


def live_streams() -> list[ReplayStream]:
    return [*replay_streams(), *octave_streams(), *sibilant_streams()]


def chunk_timestamps(stream: ReplayStream) -> list[float]:
    """Each chunk's first-sample time, as the live hosts compute it."""
    starts = accumulate(stream.chunk_sizes[:-1], initial=0)
    return [start / stream.sample_rate_hz for start in starts]


def python_decimate(stream: ReplayStream) -> list[np.ndarray]:
    decimator = StreamingDecimator(source_rate_hz=stream.sample_rate_hz)
    return [decimator.process(chunk) for chunk in stream.chunks()]


def rust_decimate(stream: ReplayStream) -> list[np.ndarray]:
    decimator = vocal_analyzer_core.StreamingDecimator(source_rate_hz=stream.sample_rate_hz)
    return [decimator.process(chunk) for chunk in stream.chunks()]
