"""Deterministic audio fixtures for streaming and realtime tests."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import NamedTuple

import numpy as np


class AudioFixture(NamedTuple):
    """A mono float waveform and its sample rate."""

    samples: np.ndarray
    sample_rate_hz: int

    @property
    def duration_s(self) -> float:
        return len(self.samples) / self.sample_rate_hz


class TimestampedChunk(NamedTuple):
    """A sample chunk with the timestamp of its first sample."""

    samples: np.ndarray
    timestamp_s: float
    sample_index: int


def sine_wave(
    *,
    frequency_hz: float = 180.0,
    sample_rate_hz: int = 16_000,
    duration_s: float = 1.0,
    amplitude: float = 0.5,
    phase: float = 0.0,
) -> AudioFixture:
    """Return a deterministic mono sine wave."""
    sample_count = round(sample_rate_hz * duration_s)
    t = np.arange(sample_count, dtype=np.float64) / sample_rate_hz
    samples = amplitude * np.sin((2.0 * np.pi * frequency_hz * t) + phase)
    return AudioFixture(samples.astype(np.float32), sample_rate_hz)


def harmonic_complex(
    *,
    frequency_hz: float = 170.0,
    sample_rate_hz: int = 16_000,
    duration_s: float = 0.080,
    amplitudes: Sequence[float] = (0.5, 0.25),
) -> AudioFixture:
    """Return a deterministic harmonic stack: ``amplitudes[k]`` scales harmonic
    ``k + 1`` of ``frequency_hz``. Lets a test weight a higher harmonic above
    the fundamental (the spectral shape behind autocorrelation octave flips)."""
    sample_count = round(sample_rate_hz * duration_s)
    t = np.arange(sample_count, dtype=np.float64) / sample_rate_hz
    samples = np.zeros(sample_count, dtype=np.float64)
    for k, amplitude in enumerate(amplitudes, start=1):
        samples += amplitude * np.sin(2.0 * np.pi * frequency_hz * k * t)
    return AudioFixture(samples.astype(np.float32), sample_rate_hz)


def silence(
    *,
    sample_rate_hz: int = 16_000,
    duration_s: float = 1.0,
) -> AudioFixture:
    """Return deterministic silence."""
    return AudioFixture(
        np.zeros(round(sample_rate_hz * duration_s), dtype=np.float32),
        sample_rate_hz,
    )


def clipped_sine(
    *,
    frequency_hz: float = 180.0,
    sample_rate_hz: int = 16_000,
    duration_s: float = 1.0,
) -> AudioFixture:
    """Return a hard-clipped waveform that should trigger clipping logic."""
    base = sine_wave(
        frequency_hz=frequency_hz,
        sample_rate_hz=sample_rate_hz,
        duration_s=duration_s,
        amplitude=1.4,
    )
    return AudioFixture(np.clip(base.samples, -1.0, 1.0).astype(np.float32), sample_rate_hz)


def deterministic_noise(
    *,
    sample_rate_hz: int = 16_000,
    duration_s: float = 1.0,
    amplitude: float = 0.1,
    seed: int = 1729,
) -> AudioFixture:
    """Return seeded white noise."""
    rng = np.random.default_rng(seed)
    samples = rng.normal(0.0, amplitude, round(sample_rate_hz * duration_s))
    return AudioFixture(samples.astype(np.float32), sample_rate_hz)


def vowel_like_harmonic(
    *,
    f0_hz: float = 180.0,
    sample_rate_hz: int = 16_000,
    duration_s: float = 1.0,
    amplitude: float = 0.5,
    formants_hz: Sequence[float] = (550.0, 1700.0, 2700.0),
    bandwidth_hz: float = 180.0,
) -> AudioFixture:
    """Return a deterministic harmonic tone with rough vowel-like emphasis."""
    if f0_hz <= 0:
        raise ValueError("f0_hz must be positive")
    if not formants_hz:
        raise ValueError("formants_hz must not be empty")
    sample_count = round(sample_rate_hz * duration_s)
    t = np.arange(sample_count, dtype=np.float64) / sample_rate_hz
    nyquist = sample_rate_hz / 2.0
    if f0_hz >= nyquist:
        raise ValueError("f0_hz must be below Nyquist")
    samples = np.zeros(sample_count, dtype=np.float64)
    harmonic = 1
    while harmonic * f0_hz < nyquist:
        frequency = harmonic * f0_hz
        envelope = max(
            np.exp(-0.5 * ((frequency - formant) / bandwidth_hz) ** 2) for formant in formants_hz
        )
        samples += (envelope / harmonic) * np.sin(2.0 * np.pi * frequency * t)
        harmonic += 1
    peak = float(np.max(np.abs(samples)))
    if peak > 0:
        samples = amplitude * samples / peak
    return AudioFixture(samples.astype(np.float32), sample_rate_hz)


def fricative_like_noise(
    *,
    sample_rate_hz: int = 16_000,
    duration_s: float = 0.5,
    amplitude: float = 0.4,
    seed: int = 4242,
) -> AudioFixture:
    """Return seeded high-frequency noise similar to an /s/-like fricative."""
    source = deterministic_noise(
        sample_rate_hz=sample_rate_hz,
        duration_s=duration_s,
        amplitude=1.0,
        seed=seed,
    ).samples.astype(np.float64)
    freqs = np.fft.rfftfreq(len(source), d=1.0 / sample_rate_hz)
    spectrum = np.fft.rfft(source)
    nyquist = sample_rate_hz / 2.0
    high = min(7_800.0, nyquist * 0.98)
    mask = (freqs >= 4_000.0) & (freqs <= high)
    spectrum[~mask] = 0.0
    filtered = np.fft.irfft(spectrum, n=len(source))
    peak = float(np.max(np.abs(filtered)))
    if peak > 0:
        filtered = amplitude * filtered / peak
    return AudioFixture(filtered.astype(np.float32), sample_rate_hz)


def alternating_voiced_unvoiced(
    *,
    sample_rate_hz: int = 16_000,
    voiced_frequency_hz: float = 180.0,
    segment_duration_s: float = 0.12,
    repetitions: int = 4,
) -> AudioFixture:
    """Return alternating voiced harmonic and unvoiced fricative-like segments."""
    segments: list[np.ndarray] = []
    for index in range(repetitions):
        voiced = vowel_like_harmonic(
            f0_hz=voiced_frequency_hz,
            sample_rate_hz=sample_rate_hz,
            duration_s=segment_duration_s,
        ).samples
        unvoiced = fricative_like_noise(
            sample_rate_hz=sample_rate_hz,
            duration_s=segment_duration_s,
            seed=10_000 + index,
        ).samples
        segments.extend((voiced, unvoiced))
    return AudioFixture(np.concatenate(segments).astype(np.float32), sample_rate_hz)


def chunk_samples(samples: np.ndarray, chunk_sizes: Iterable[int]) -> list[np.ndarray]:
    """Split samples by an explicit sample-count pattern."""
    chunks: list[np.ndarray] = []
    cursor = 0
    sizes = tuple(chunk_sizes)
    if not sizes:
        raise ValueError("chunk_sizes must not be empty")
    size_index = 0
    while cursor < len(samples):
        size = sizes[size_index % len(sizes)]
        if size <= 0:
            raise ValueError("chunk sizes must be positive")
        next_cursor = min(len(samples), cursor + size)
        chunks.append(samples[cursor:next_cursor].copy())
        cursor = next_cursor
        size_index += 1
    return chunks


def chunk_20ms(samples: np.ndarray, sample_rate_hz: int) -> list[np.ndarray]:
    """Split samples into exact 20 ms chunks, with a final partial if needed."""
    return chunk_samples(samples, (round(sample_rate_hz * 0.020),))


def awkward_chunks(samples: np.ndarray, sample_rate_hz: int) -> list[np.ndarray]:
    """Split samples across intentionally awkward non-20 ms boundaries."""
    base = max(1, round(sample_rate_hz * 0.020))
    return chunk_samples(
        samples,
        (
            max(1, base // 3),
            base + max(1, base // 7),
            max(1, base // 2),
            base * 2 + 17,
            max(1, base - 11),
        ),
    )


def timestamped_chunks(
    samples: np.ndarray,
    sample_rate_hz: int,
    chunks: Sequence[np.ndarray],
) -> list[TimestampedChunk]:
    """Attach monotonic timestamps and source offsets to existing chunks."""
    timestamped: list[TimestampedChunk] = []
    cursor = 0
    for chunk in chunks:
        timestamped.append(
            TimestampedChunk(
                samples=chunk,
                timestamp_s=cursor / sample_rate_hz,
                sample_index=cursor,
            )
        )
        cursor += len(chunk)
    if cursor != len(samples):
        raise ValueError("chunks do not cover the source samples exactly")
    return timestamped
