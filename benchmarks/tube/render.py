"""Render a tube-model voice and report the resonances that shaped it.

The source is generated at a multiple of the output rate, cut into overlapping
windowed frames and filtered in the frequency domain by the transfer function of the
tract at each frame's center. Windows sum to one, so a tract that does not move is
filtered exactly; a moving tract is filtered by the shape it had when each stretch of
source was produced. The spectrum is cut at the output band before the inverse
transform, which also resamples to the output rate. Radiated pressure is proportional
to the derivative of lip flow, so the tract's volume-velocity transfer function is
applied to the flow derivative directly.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from benchmarks.tube.source import SourceSpec, render_source
from benchmarks.tube.tract import Resonance, Tract, resonances, transfer_function

OVERSAMPLE = 4
HOP_S = 0.005
TAIL_S = 0.070
BAND_EDGE = 0.92
PEAK = 0.5
FADE_S = 0.02


@dataclass(frozen=True)
class Render:
    """Audio and the truth that produced it."""

    samples: np.ndarray
    sample_rate_hz: int
    frame_times_s: np.ndarray
    frame_resonances: tuple[tuple[Resonance, ...], ...]


def _band_response(tract: Tract, bins: int, sample_rate_hz: int, fft_size: int) -> np.ndarray:
    """Transfer function on the output band with a raised-cosine edge below Nyquist."""
    frequencies = np.arange(bins) * (sample_rate_hz * OVERSAMPLE / fft_size)
    edge = BAND_EDGE * sample_rate_hz / 2.0
    ramp = np.clip((frequencies - edge) / (sample_rate_hz / 2.0 - edge), 0.0, 1.0)
    return transfer_function(tract, frequencies) * (0.5 + 0.5 * np.cos(np.pi * ramp))


def render(
    tract_at: Callable[[float], Tract],
    f0_at: Callable[[float], float],
    source: SourceSpec,
    duration_s: float,
    *,
    sample_rate_hz: int = 48_000,
    max_resonance_hz: float = 6_500.0,
) -> Render:
    """Render ``duration_s`` of voice and the per-frame resonances."""
    high_rate = sample_rate_hz * OVERSAMPLE
    hop = round(HOP_S * high_rate)
    if hop % OVERSAMPLE:
        raise ValueError("the hop must be a whole number of output samples")
    excitation = render_source(source, f0_at, duration_s, high_rate)
    fade = round(FADE_S * high_rate)
    ramp = 0.5 - 0.5 * np.cos(np.pi * np.arange(fade) / fade)
    excitation[:fade] *= ramp
    excitation[-fade:] *= ramp[::-1]
    window = np.hanning(2 * hop + 1)[:-1]
    fft_size = 1 << int(np.ceil(np.log2(2 * hop + TAIL_S * high_rate)))
    bins = fft_size // (2 * OVERSAMPLE) + 1
    out_size = fft_size // OVERSAMPLE
    frames = len(excitation) // hop + 1
    padded = np.concatenate([np.zeros(hop), excitation, np.zeros(2 * hop)])
    output = np.zeros(frames * (hop // OVERSAMPLE) + out_size)
    responses: dict[Tract, np.ndarray] = {}
    truths: dict[Tract, tuple[Resonance, ...]] = {}
    frame_times = np.arange(frames) * HOP_S
    frame_truth = []
    for index, time in enumerate(frame_times):
        tract = tract_at(float(min(time, duration_s)))
        if tract not in responses:
            responses[tract] = _band_response(tract, bins, sample_rate_hz, fft_size)
            truths[tract] = resonances(tract, max_frequency_hz=max_resonance_hz)
        frame_truth.append(truths[tract])
        segment = padded[index * hop : index * hop + 2 * hop] * window
        spectrum = np.fft.rfft(segment, fft_size)[:bins] * responses[tract]
        start = index * (hop // OVERSAMPLE)
        output[start : start + out_size] += np.fft.irfft(spectrum, out_size) / OVERSAMPLE
    # Frame ``index`` is centered on source time ``index * hop``; drop the lead-in hop.
    lead = hop // OVERSAMPLE
    samples = output[
        lead : lead + round(duration_s * sample_rate_hz) + round(TAIL_S * sample_rate_hz)
    ]
    return Render(
        samples * (PEAK / np.max(np.abs(samples))),
        sample_rate_hz,
        frame_times,
        tuple(frame_truth),
    )
