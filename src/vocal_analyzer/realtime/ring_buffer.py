"""Bounded mono sample buffering and fixed-hop frame scheduling."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

import numpy as np


@dataclass(frozen=True)
class FramePosition:
    """One scheduled analysis frame position."""

    packet_index: int
    sample_index: int
    timestamp_s: float


class MonoRingBuffer:
    """Fixed-size chronological ring buffer for mono float samples."""

    def __init__(self, *, sample_rate_hz: int, max_duration_s: float) -> None:
        if sample_rate_hz <= 0:
            raise ValueError("sample_rate_hz must be positive")
        if max_duration_s <= 0:
            raise ValueError("max_duration_s must be positive")
        self.sample_rate_hz = sample_rate_hz
        self.capacity_samples = max(1, round(sample_rate_hz * max_duration_s))
        self._buffer = np.zeros(self.capacity_samples, dtype=np.float32)
        self._write_pos = 0
        self._size = 0
        self._total_samples_written = 0
        self._last_timestamp_s: float | None = None

    @property
    def size(self) -> int:
        return self._size

    @property
    def total_samples_written(self) -> int:
        return self._total_samples_written

    @property
    def duration_s(self) -> float:
        return self._size / self.sample_rate_hz

    def append(self, samples: np.ndarray, *, timestamp_s: float) -> None:
        """Append mono samples at a monotonic source timestamp."""
        if not isfinite(timestamp_s) or timestamp_s < 0:
            raise ValueError("timestamp_s must be finite and non-negative")
        if self._last_timestamp_s is not None and timestamp_s < self._last_timestamp_s:
            raise ValueError("timestamp_s must be monotonic")
        mono = np.asarray(samples, dtype=np.float32)
        if mono.ndim != 1:
            raise ValueError("samples must be a mono 1-D array")
        if not np.all(np.isfinite(mono)):
            raise ValueError("samples must be finite")
        self._last_timestamp_s = timestamp_s
        if len(mono) == 0:
            return

        if len(mono) >= self.capacity_samples:
            tail = mono[-self.capacity_samples:]
            self._buffer[:] = tail
            self._write_pos = 0
            self._size = self.capacity_samples
            self._total_samples_written += len(mono)
            return

        first = min(len(mono), self.capacity_samples - self._write_pos)
        self._buffer[self._write_pos:self._write_pos + first] = mono[:first]
        remaining = len(mono) - first
        if remaining:
            self._buffer[:remaining] = mono[first:]
        self._write_pos = (self._write_pos + len(mono)) % self.capacity_samples
        self._size = min(self.capacity_samples, self._size + len(mono))
        self._total_samples_written += len(mono)

    def latest(self, duration_s: float) -> np.ndarray:
        """Return up to the latest duration of samples in chronological order."""
        if duration_s <= 0:
            raise ValueError("duration_s must be positive")
        sample_count = min(round(duration_s * self.sample_rate_hz), self._size)
        return self.latest_samples(sample_count)

    def latest_samples(self, sample_count: int) -> np.ndarray:
        if sample_count < 0:
            raise ValueError("sample_count must be non-negative")
        sample_count = min(sample_count, self._size)
        if sample_count == 0:
            return np.array([], dtype=np.float32)
        start = (self._write_pos - sample_count) % self.capacity_samples
        if start + sample_count <= self.capacity_samples:
            return self._buffer[start:start + sample_count].copy()
        first = self.capacity_samples - start
        return np.concatenate((self._buffer[start:], self._buffer[:sample_count - first])).copy()


class FrameScheduler:
    """Emit fixed-hop frame positions across arbitrary packet boundaries."""

    def __init__(self, *, sample_rate_hz: int, hop_duration_s: float = 0.020) -> None:
        if sample_rate_hz <= 0:
            raise ValueError("sample_rate_hz must be positive")
        if hop_duration_s <= 0:
            raise ValueError("hop_duration_s must be positive")
        self.sample_rate_hz = sample_rate_hz
        self.hop_samples = max(1, round(sample_rate_hz * hop_duration_s))
        self._samples_seen = 0
        self._next_frame_sample = 0
        self._packet_index = 0
        self._last_timestamp_s: float | None = None

    @property
    def samples_seen(self) -> int:
        return self._samples_seen

    def accept(self, sample_count: int, *, timestamp_s: float) -> list[FramePosition]:
        """Advance by one input chunk and return newly crossed frame positions."""
        if sample_count < 0:
            raise ValueError("sample_count must be non-negative")
        if not isfinite(timestamp_s) or timestamp_s < 0:
            raise ValueError("timestamp_s must be finite and non-negative")
        if self._last_timestamp_s is not None and timestamp_s < self._last_timestamp_s:
            raise ValueError("timestamp_s must be monotonic")
        self._last_timestamp_s = timestamp_s
        chunk_start = self._samples_seen
        chunk_end = chunk_start + sample_count
        frames: list[FramePosition] = []
        while self._next_frame_sample < chunk_end:
            offset = self._next_frame_sample - chunk_start
            frames.append(
                FramePosition(
                    packet_index=self._packet_index,
                    sample_index=self._next_frame_sample,
                    timestamp_s=timestamp_s + (offset / self.sample_rate_hz),
                )
            )
            self._packet_index += 1
            self._next_frame_sample += self.hop_samples
        self._samples_seen = chunk_end
        return frames
