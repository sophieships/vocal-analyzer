"""The replay set the Rust core is compared on.

Synthetic and recorded streams at the two microphone rates the live path sees, cast to
float32 as the capture worklet sends them, and split into 20 ms chunks and into awkward
chunks. The recordings are 16 kHz, so they are upsampled to each rate first.
"""

from __future__ import annotations

import wave
from collections.abc import Callable
from itertools import pairwise
from pathlib import Path
from typing import NamedTuple

import numpy as np
import vocal_analyzer_core
from scipy.signal import resample_poly

from tests.helpers import streaming_audio as audio
from vocal_analyzer.realtime.resampling import StreamingDecimator

REPO = Path(__file__).resolve().parents[2]
RECORDINGS = {
    "cmu-slt-a0001": REPO / "spikes/fixtures/cmu-slt-a0001.wav",
    "jfk": REPO / "web/browser-speech/fixtures/jfk.wav",
}
RECORDING_SECONDS = 4.0
# Polyphase factors from the recordings' 16 kHz to each microphone rate.
MICROPHONE_RATES = {48_000: (3, 1), 44_100: (441, 160)}


class ReplayStream(NamedTuple):
    name: str
    samples: np.ndarray
    sample_rate_hz: int
    chunk_sizes: tuple[int, ...]

    def chunks(self) -> list[np.ndarray]:
        bounds = np.cumsum((0, *self.chunk_sizes))
        return [self.samples[start:end] for start, end in pairwise(bounds)]


def _synthetic(rate: int) -> dict[str, np.ndarray]:
    return {
        "sine-220": audio.sine_wave(frequency_hz=220.0, sample_rate_hz=rate).samples,
        "clipped-sine": audio.clipped_sine(sample_rate_hz=rate).samples,
        "vowel-180": audio.vowel_like_harmonic(f0_hz=180.0, sample_rate_hz=rate).samples,
        "vowel-260": audio.vowel_like_harmonic(f0_hz=260.0, sample_rate_hz=rate).samples,
        "noise": audio.deterministic_noise(sample_rate_hz=rate).samples,
        "fricative": audio.fricative_like_noise(sample_rate_hz=rate).samples,
        "alternating": audio.alternating_voiced_unvoiced(sample_rate_hz=rate).samples,
        "silence": audio.silence(sample_rate_hz=rate, duration_s=0.5).samples,
    }


def _recording(path: Path, rate: int) -> np.ndarray:
    with wave.open(str(path), "rb") as reader:
        assert reader.getframerate() == 16_000 and reader.getsampwidth() == 2
        frames = reader.readframes(int(16_000 * RECORDING_SECONDS))
    pcm = np.frombuffer(frames, dtype="<i2").astype(np.float64) / 32768.0
    up, down = MICROPHONE_RATES[rate]
    return resample_poly(pcm, up, down)


CHUNKINGS: dict[str, Callable[[np.ndarray, int], list[np.ndarray]]] = {
    "20ms": audio.chunk_20ms,
    "awkward": audio.awkward_chunks,
}


def replay_streams() -> list[ReplayStream]:
    streams = []
    for rate in MICROPHONE_RATES:
        signals = _synthetic(rate)
        signals.update({name: _recording(path, rate) for name, path in RECORDINGS.items()})
        for signal_name, signal in signals.items():
            samples = np.asarray(signal, dtype=np.float32)
            for chunking, split in CHUNKINGS.items():
                sizes = tuple(len(chunk) for chunk in split(samples, rate))
                name = f"{signal_name}-{rate}-{chunking}"
                streams.append(ReplayStream(name, samples, rate, sizes))
    return streams


def python_decimate(stream: ReplayStream) -> list[np.ndarray]:
    decimator = StreamingDecimator(source_rate_hz=stream.sample_rate_hz)
    return [decimator.process(chunk) for chunk in stream.chunks()]


def rust_decimate(stream: ReplayStream) -> list[np.ndarray]:
    decimator = vocal_analyzer_core.StreamingDecimator(source_rate_hz=stream.sample_rate_hz)
    return [decimator.process(chunk) for chunk in stream.chunks()]
