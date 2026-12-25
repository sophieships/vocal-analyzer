"""Synthetic voices whose pitch, formants, levels and noise are known by construction.

Nothing here uses the app or the repository's own synthesizers, so an error shared
with them cannot hide. Vowels are sums of harmonics whose amplitudes come from the
analytic transfer function of a cascade of formant resonators. The true value of a
measurement then follows from the parameters and never from an analysis tool.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

RATE = 44_100

# Formant centers (Hz) and bandwidths (Hz) used across the comparisons. ``neutral``
# tracts are uniform tubes, so their formant spacing is exactly 2 * F1.
VOWELS: dict[str, tuple[tuple[float, ...], tuple[float, ...]]] = {
    "neutral_long": ((500.0, 1500.0, 2500.0, 3500.0, 4500.0), (60.0, 80.0, 110.0, 150.0, 200.0)),
    "neutral_short": ((580.0, 1740.0, 2900.0, 4060.0, 5220.0), (60.0, 80.0, 110.0, 150.0, 200.0)),
    "a_low": ((730.0, 1090.0, 2440.0, 3400.0, 4500.0), (80.0, 90.0, 120.0, 150.0, 200.0)),
    "i_low": ((270.0, 2290.0, 3010.0, 3600.0, 4500.0), (50.0, 100.0, 130.0, 160.0, 200.0)),
    "u_low": ((300.0, 870.0, 2240.0, 3300.0, 4500.0), (55.0, 80.0, 110.0, 150.0, 200.0)),
    "a_high": ((850.0, 1220.0, 2810.0, 4000.0, 5200.0), (90.0, 100.0, 130.0, 170.0, 220.0)),
    "i_high": ((310.0, 2790.0, 3310.0, 4200.0, 5200.0), (55.0, 110.0, 140.0, 170.0, 220.0)),
    "u_high": ((370.0, 950.0, 2670.0, 3900.0, 5200.0), (60.0, 90.0, 120.0, 160.0, 220.0)),
}


@dataclass
class Voice:
    """Samples with the values they were built from."""

    name: str
    samples: np.ndarray
    rate: int
    truth: dict[str, Any] = field(default_factory=dict)


def resonance_gain(
    freqs: np.ndarray, formants: tuple[float, ...], bandwidths: tuple[float, ...]
) -> np.ndarray:
    """Return the complex gain of an all-pole tract with unit gain at 0 Hz.

    Poles above the listed formants continue at the mean spacing up to 20 kHz,
    as in a lossless tube, so the envelope has no artificial cutoff.
    """
    f_all, b_all = list(formants), list(bandwidths)
    spacing = (formants[-1] - formants[0]) / (len(formants) - 1)
    while f_all[-1] + spacing < 20_000:
        f_all.append(f_all[-1] + spacing)
        b_all.append(min(b_all[-1] * 1.15, 800.0))
    s = 2j * np.pi * np.asarray(freqs, dtype=float)
    gain = np.ones_like(s)
    for f, b in zip(f_all, b_all, strict=True):
        pole = -np.pi * b + 2j * np.pi * f
        gain *= abs(pole) ** 2 / ((s - pole) * (s - np.conj(pole)))
    return gain


def harmonic_amplitudes(
    f0: float,
    formants: tuple[float, ...],
    bandwidths: tuple[float, ...],
    tilt_db_per_octave: float,
    top_hz: float,
) -> np.ndarray:
    """Return complex harmonic amplitudes 1..K for a constant pitch below ``top_hz``."""
    k = np.arange(1, int(top_hz // f0) + 1)
    source = 10.0 ** (tilt_db_per_octave * np.log2(k) / 20.0)
    return source * resonance_gain(k * f0, formants, bandwidths)


def vowel(
    f0: float | np.ndarray,
    vowel_name: str = "neutral_long",
    *,
    seconds: float = 2.0,
    tilt_db_per_octave: float = -6.0,
    hnr_db: float | None = None,
    rms: float = 0.05,
    rate: int = RATE,
    seed: int = 1,
    formants: tuple[float, ...] | None = None,
    bandwidths: tuple[float, ...] | None = None,
    fade_s: float = 0.0,
    name: str | None = None,
) -> Voice:
    """Build one vowel by adding harmonics.

    ``f0`` is a constant or one value per sample. ``tilt_db_per_octave`` is the slope of the
    radiated source: -6 is a common modal value, -12 is breathier. ``hnr_db`` adds white
    noise at that power ratio across the full band.
    """
    n = round(seconds * rate)
    contour = np.asarray(f0, dtype=float) if isinstance(f0, np.ndarray) else np.full(n, float(f0))
    n = len(contour)
    fs, bs = VOWELS[vowel_name]
    fs, bs = formants or fs, bandwidths or bs
    phase = 2 * np.pi * (np.cumsum(contour) - contour[0] / 2) / rate
    top = 0.47 * rate
    x = np.zeros(n)
    for k in range(1, int(top // contour.min()) + 1):
        freqs = k * contour
        live = freqs < top
        if not live.any():
            break
        if np.ptp(contour) == 0:
            gain = resonance_gain(np.array([k * contour[0]]), fs, bs)[0]
        else:
            grid = np.linspace(freqs.min(), freqs.max(), 400)
            table = resonance_gain(grid, fs, bs)
            gain = np.interp(freqs, grid, table.real) + 1j * np.interp(freqs, grid, table.imag)
        level = 10.0 ** (tilt_db_per_octave * np.log2(k) / 20.0)
        x += np.where(live, level * np.real(gain * np.exp(1j * k * phase)), 0.0)
    if fade_s:
        ramp = np.minimum(1.0, np.arange(n) / (fade_s * rate))
        x *= ramp * ramp[::-1]
    x *= rms / np.sqrt(np.mean(x**2))
    if hnr_db is not None:
        noise = np.random.default_rng(seed).standard_normal(n)
        noise *= rms * 10 ** (-hnr_db / 20.0) / np.sqrt(np.mean(noise**2))
        x = x + noise
    truth: dict[str, Any] = {
        "f0": contour,
        "formants": fs,
        "bandwidths": bs,
        "tilt_db_per_octave": tilt_db_per_octave,
        "hnr_db": hnr_db,
        "rms": rms,
    }
    if np.ptp(contour) == 0:
        amps = np.abs(harmonic_amplitudes(contour[0], fs, bs, tilt_db_per_octave, top))
        truth["harmonic_db"] = 20 * np.log10(amps / amps[0])
    return Voice(name or f"{vowel_name}_{np.median(contour):.0f}Hz", x, rate, truth)


def pulsed_vowel(
    f0: float,
    vowel_name: str = "neutral_long",
    *,
    seconds: float = 3.0,
    jitter_percent: float = 0.0,
    shimmer_percent: float = 0.0,
    rms: float = 0.05,
    rate: int = RATE,
    seed: int = 1,
    name: str | None = None,
) -> Voice:
    """Build a vowel from single glottal pulses with known period and amplitude changes.

    Each pulse is the tract's impulse response placed at an exact, non-integer time.
    ``truth`` holds the local jitter and shimmer computed from the pulse list itself:
    the mean absolute difference between neighbors divided by the mean, in percent.
    """
    rng = np.random.default_rng(seed)
    count = int(seconds * f0)
    # For independent Gaussian values, E|a - b| = 2 * sd / sqrt(pi).
    to_sd = np.sqrt(np.pi) / 2 / 100
    periods = (1 + rng.standard_normal(count) * jitter_percent * to_sd) / f0
    amps = np.maximum(0.05, 1 + rng.standard_normal(count) * shimmer_percent * to_sd)
    times = 0.02 + np.concatenate([[0.0], np.cumsum(periods[:-1])])
    n = round((times[-1] + 0.05) * rate)
    size = 1 << int(np.ceil(np.log2(n)))
    freqs = np.fft.rfftfreq(size, 1 / rate)
    fs, bs = VOWELS[vowel_name]
    # -12 dB/octave source with +6 radiation above 100 Hz, band-limited below Nyquist.
    shape = (
        resonance_gain(freqs, fs, bs) * (1j * freqs / (100 + 1j * freqs)) / (1 + 1j * freqs / 100)
    )
    shape *= np.where(freqs < 0.45 * rate, 1.0, 0.0)
    spectrum = np.zeros(len(freqs), dtype=complex)
    for t, a in zip(times, amps, strict=True):
        spectrum += a * np.exp(-2j * np.pi * freqs * t)
    x = np.fft.irfft(spectrum * shape, size)[:n]
    x *= rms / np.sqrt(np.mean(x**2))
    diffs = np.diff(times)
    truth: dict[str, Any] = {
        "f0": f0,
        "pulse_times": times,
        "pulse_amplitudes": amps,
        "jitter_percent": 100 * np.mean(np.abs(np.diff(diffs))) / np.mean(diffs),
        "shimmer_percent": 100 * np.mean(np.abs(np.diff(amps))) / np.mean(amps),
        "formants": fs,
        "bandwidths": bs,
    }
    return Voice(name or f"pulsed_{f0:.0f}Hz_j{jitter_percent}_s{shimmer_percent}", x, rate, truth)


def shaped_noise(
    power_density, *, seconds: float = 0.3, rms: float = 0.03, rate: int = RATE, seed: int = 1
) -> np.ndarray:
    """Return noise whose power density follows ``power_density(frequency_hz)``."""
    n = round(seconds * rate)
    freqs = np.fft.rfftfreq(n, 1 / rate)
    white = np.fft.rfft(np.random.default_rng(seed).standard_normal(n))
    x = np.fft.irfft(white * np.sqrt(np.maximum(power_density(freqs), 0.0)), n)
    return x * rms / np.sqrt(np.mean(x**2))


def density_moments(power_density, low_hz: float, high_hz: float) -> dict[str, float]:
    """Return the four spectral moments of a power density between two edges."""
    f = np.linspace(low_hz, high_hz, 20_001)
    p = power_density(f)
    p = p / p.sum()
    center = float((f * p).sum())
    var = float(((f - center) ** 2 * p).sum())
    return {
        "cog": center,
        "spread": var**0.5,
        "skewness": float(((f - center) ** 3 * p).sum()) / var**1.5,
        "kurtosis": float(((f - center) ** 4 * p).sum()) / var**2 - 3.0,
    }


def silence(seconds: float, rate: int = RATE, floor_rms: float = 1e-5, seed: int = 9) -> np.ndarray:
    """Return a near-silent stretch with a tiny noise floor, as a real recorder leaves."""
    return np.random.default_rng(seed).standard_normal(round(seconds * rate)) * floor_rms


def glide(start_hz: float, end_hz: float, seconds: float, rate: int = RATE) -> np.ndarray:
    """Return a contour that moves evenly in semitones."""
    n = round(seconds * rate)
    return start_hz * (end_hz / start_hz) ** (np.arange(n) / max(n - 1, 1))
