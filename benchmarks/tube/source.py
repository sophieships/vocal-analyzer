"""Glottal flow-derivative source: Liljencrants-Fant pulses with perturbation and noise.

The pulse shape follows Fant, Liljencrants and Lin (1985) and is set by the single
parameter Rd (Fant 1995, "The LF-model revisited"): about 0.3 is pressed, 1.0 modal
and 2.7 breathy. Each cycle is evaluated analytically at the sample instants, so
cycle boundaries are not rounded to samples.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

RD_MIN = 0.3
RD_MAX = 2.7


@dataclass(frozen=True)
class LfShape:
    """LF timing in fractions of the period and the two solved exponents."""

    tp: float
    te: float
    ta: float
    alpha: float
    epsilon: float
    e0: float


def _bisect(function: Callable[[float], float], low: float, high: float) -> float:
    """Root of a function whose sign differs at the two ends."""
    f_low = function(low)
    if f_low * function(high) > 0.0:
        raise ValueError("no sign change in the bracket")
    for _ in range(200):
        middle = 0.5 * (low + high)
        f_middle = function(middle)
        if f_low * f_middle <= 0.0:
            high = middle
        else:
            low, f_low = middle, f_middle
    return 0.5 * (low + high)


def lf_shape(rd: float) -> LfShape:
    """Solve the LF pulse for a unit period and unit negative peak."""
    if not RD_MIN <= rd <= RD_MAX:
        raise ValueError(f"Rd must lie in [{RD_MIN}, {RD_MAX}]")
    ra = (-1.0 + 4.8 * rd) / 100.0
    rk = (22.4 + 11.8 * rd) / 100.0
    rg = rk / (4.0 * (0.11 * rd / (0.5 + 1.2 * rk) - ra))
    tp = 1.0 / (2.0 * rg)
    te = tp * (1.0 + rk)
    ta = ra
    closing = 1.0 - te
    epsilon = _bisect(
        lambda value: value * ta - 1.0 + np.exp(-value * closing), 1e-6 + 1.0 / ta * 1e-3, 1e4
    )
    return_area = -(
        (1.0 - np.exp(-epsilon * closing)) / epsilon - closing * np.exp(-epsilon * closing)
    ) / (epsilon * ta)
    omega = np.pi / tp

    def e0_for(alpha: float) -> float:
        return float(-1.0 / (np.exp(alpha * te) * np.sin(omega * te)))

    def net_area(alpha: float) -> float:
        open_area = (
            e0_for(alpha)
            * (
                np.exp(alpha * te) * (alpha * np.sin(omega * te) - omega * np.cos(omega * te))
                + omega
            )
            / (alpha**2 + omega**2)
        )
        return float(open_area + return_area)

    alpha = _bisect(net_area, -60.0, 60.0)
    return LfShape(tp, te, ta, alpha, float(epsilon), e0_for(alpha))


def lf_derivative(shape: LfShape, phase: np.ndarray) -> np.ndarray:
    """Flow derivative at period fractions in [0, 1); the negative peak is -1."""
    phase = np.asarray(phase, dtype=float)
    opening = shape.e0 * np.exp(shape.alpha * phase) * np.sin(np.pi * phase / shape.tp)
    closing = -(
        np.exp(-shape.epsilon * (phase - shape.te)) - np.exp(-shape.epsilon * (1.0 - shape.te))
    ) / (shape.epsilon * shape.ta)
    return np.where(phase <= shape.te, opening, closing)


@dataclass(frozen=True)
class SourceSpec:
    """Voice source settings for one render."""

    rd: float = 1.0
    jitter_percent: float = 0.0
    shimmer_percent: float = 0.0
    aspiration_db: float | None = None
    seed: int = 0


def cycle_onsets(
    f0_at: Callable[[float], float],
    duration_s: float,
    jitter_percent: float,
    rng: np.random.Generator,
) -> tuple[np.ndarray, np.ndarray]:
    """Onset time and period of every cycle that starts inside the render."""
    onsets: list[float] = []
    periods: list[float] = []
    time = 0.0
    while time < duration_s:
        period = (1.0 + 0.01 * jitter_percent * rng.standard_normal()) / f0_at(time)
        onsets.append(time)
        periods.append(period)
        time += period
    return np.array(onsets), np.array(periods)


def render_source(
    spec: SourceSpec,
    f0_at: Callable[[float], float],
    duration_s: float,
    sample_rate_hz: float,
) -> np.ndarray:
    """Flow derivative sampled at ``sample_rate_hz``.

    Aspiration is white noise scaled to ``aspiration_db`` relative to the voiced
    signal's RMS and modulated by the open phase of each cycle.
    """
    rng = np.random.default_rng(spec.seed)
    shape = lf_shape(spec.rd)
    onsets, periods = cycle_onsets(f0_at, duration_s, spec.jitter_percent, rng)
    gains = 1.0 + 0.01 * spec.shimmer_percent * rng.standard_normal(len(onsets))
    times = np.arange(round(duration_s * sample_rate_hz)) / sample_rate_hz
    cycle = np.clip(np.searchsorted(onsets, times, side="right") - 1, 0, len(onsets) - 1)
    phase = np.clip((times - onsets[cycle]) / periods[cycle], 0.0, 1.0 - 1e-12)
    voiced = gains[cycle] * lf_derivative(shape, phase) * np.sqrt(periods[cycle] * f0_at(0.0))
    if spec.aspiration_db is None:
        return voiced
    envelope = np.where(phase <= shape.te, 0.5 - 0.5 * np.cos(2.0 * np.pi * phase / shape.te), 0.0)
    noise = rng.standard_normal(len(times)) * (0.25 + 0.75 * envelope)
    target = np.sqrt(np.mean(voiced**2)) * 10.0 ** (spec.aspiration_db / 20.0)
    return voiced + noise * target / np.sqrt(np.mean(noise**2))
