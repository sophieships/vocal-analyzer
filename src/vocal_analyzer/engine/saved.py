"""Shared mono input and frame sampling for the saved Rust estimators."""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass

import numpy as np
import parselmouth

if sys.platform == "emscripten":
    import wasm_batch as core
else:
    import vocal_analyzer_core as core


__all__ = ["BurgTrack", "burg", "core", "pcm"]


def pcm(sound: parselmouth.Sound) -> tuple[np.ndarray, int]:
    samples = sound.values[0] if sound.n_channels == 1 else sound.values.mean(axis=0)
    return samples, round(sound.sampling_frequency)


@dataclass(frozen=True)
class BurgTrack:
    frames: np.ndarray

    @property
    def n_frames(self) -> int:
        return len(self.frames)

    def get_time_from_frame_number(self, number: int) -> float:
        return float(self.frames[number - 1, 0])

    def _sample(self, column: int, time: float) -> float:
        if not self.n_frames:
            return math.nan
        # The saved grid has a 10 ms hop. Never interpolate across a missing pole.
        position = (time - self.frames[0, 0]) * 100
        nearest = round(position)
        if not 0 <= nearest < self.n_frames:
            return math.nan
        value = self.frames[nearest, column]
        offset = position - nearest
        neighbor = nearest + (1 if offset > 0 else -1)
        if 0 <= neighbor < self.n_frames and abs(offset) > 1e-9:
            value += abs(offset) * (self.frames[neighbor, column] - value)
        return float(value)

    def get_value_at_time(self, index: int, time: float) -> float:
        return self._sample(index, time)

    def get_bandwidth_at_time(self, index: int, time: float) -> float:
        return self._sample(index + 5, time)


def burg(
    sound: parselmouth.Sound, *, maximum_formant: float, max_number_of_formants: int
) -> BurgTrack:
    frames = core.burg_formants(*pcm(sound), round(maximum_formant), max_number_of_formants)
    frames[:, 0] += sound.xmin
    frames[frames == 0] = np.nan
    return BurgTrack(frames)


def measure(name: str, x: object = (), y: object = (), *args: float) -> np.ndarray:
    return core.saved_measure(
        name, *(np.ascontiguousarray(a, dtype=float).ravel() for a in (x, y, args))
    )


def optional(value: float) -> float | None:
    return None if math.isnan(value) else float(value)
