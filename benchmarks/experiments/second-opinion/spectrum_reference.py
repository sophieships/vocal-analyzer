"""Signals and reference measurements behind `spectrum_numbers.py`."""

from __future__ import annotations

from collections.abc import Callable
from functools import cache

import numpy as np
import opensmile
from app_numbers import sound_of
from parselmouth.praat import call
from voices import (
    RATE,
    VOWELS,
    density_moments,
    harmonic_amplitudes,
    resonance_gain,
    shaped_noise,
    silence,
    vowel,
)

Density = Callable[[np.ndarray], np.ndarray]

# The app fits its slope to these 100 Hz bands, from 100 Hz to 5 kHz.
BAND_CENTERS = 100.0 * np.arange(1, 50) + 50.0


def _slope(levels_db: np.ndarray) -> float:
    """Return dB per octave of one level per 100 Hz band."""
    return float(np.polyfit(np.log2(BAND_CENTERS), levels_db, 1)[0])


def ltas_truth(f0: float, vowel_name: str, tilt: float) -> dict[str, float]:
    """Return the values that follow from the harmonics and from the tract itself.

    The two level differences come from the harmonics inside each published band. The slope
    comes from the smooth envelope, which does not depend on pitch.
    """
    power = np.abs(harmonic_amplitudes(f0, *VOWELS[vowel_name], tilt, 5000.0)) ** 2
    freqs = f0 * np.arange(1, len(power) + 1)
    low = power[(freqs >= 50) & (freqs < 1000)].sum() / 950
    high = power[(freqs >= 1000) & (freqs < 5000)].sum() / 4000
    peak_low = power[freqs < 2000].max()
    peak_high = power[(freqs >= 2000) & (freqs < 5000)].max()
    envelope = 20 * np.log10(np.abs(resonance_gain(BAND_CENTERS, *VOWELS[vowel_name])))
    return {
        "alpha_ratio": 10 * np.log10(high / low),
        "hammarberg_index": 10 * np.log10(peak_low / peak_high),
        "spectral_slope": _slope(envelope + tilt * np.log2(BAND_CENTERS)),
    }


def praat_ltas(samples: np.ndarray, rate: int) -> dict[str, float]:
    ltas = call(sound_of(samples, rate), "To Ltas", 100)
    maxima = [
        call(ltas, "Get maximum", low, high, "None") for low, high in ((0, 2000), (2000, 5000))
    ]
    trend = call(ltas, "Report spectral tilt", 100, 5000, "Logarithmic", "Least squares")
    per_decade = float(trend.split("Slope:")[1].split()[0])
    return {
        "alpha_ratio": call(ltas, "Get slope", 50, 1000, 1000, 5000, "energy"),
        "hammarberg_index": maxima[0] - maxima[1],
        "spectral_slope": per_decade * np.log10(2),
    }


@cache
def _smile() -> opensmile.Smile:
    return opensmile.Smile(
        feature_set=opensmile.FeatureSet.eGeMAPSv02,
        feature_level=opensmile.FeatureLevel.Functionals,
    )


def second_ltas(samples: np.ndarray, rate: int) -> dict[str, float]:
    """Use openSMILE for the level differences and pitch-corrected bands for the slope."""
    row = _smile().process_signal(samples, rate).iloc[0]
    sound = sound_of(samples, rate)
    ltas = call(sound, "To Ltas (pitch-corrected)", 75, 600, 5000, 100, 1e-4, 0.02, 1.3)
    levels = np.array([call(ltas, "Get value in bin", i) for i in range(2, 51)])
    return {
        # openSMILE sums each band. The app averages, which subtracts the width ratio.
        "alpha_ratio": float(row["alphaRatioV_sma3nz_amean"]) - 10 * np.log10(4000 / 950),
        "hammarberg_index": float(row["hammarbergIndexV_sma3nz_amean"]),
        "spectral_slope": _slope(levels),
    }


def wavering(center_hz: float, seconds: float = 2.0) -> np.ndarray:
    """Return a contour that moves three semitones each way, about as much as speech."""
    t = np.arange(round(seconds * RATE)) / RATE
    return center_hz * 2 ** (3 * np.sin(2 * np.pi * 1.5 * t) / 12)


def peak_density(center: float, width: float, floor: float = 0.0) -> Density:
    """Return a Gaussian power density over a flat floor."""
    return lambda f: np.exp(-0.5 * ((f - center) / width) ** 2) + floor


def utterance(densities: list[Density]) -> tuple[np.ndarray, list[tuple[int, int]]]:
    """Return vowels with one 200 ms hiss after each, and where each hiss lies."""
    parts = [silence(0.1)]
    spans = []
    for i, density in enumerate(densities):
        parts += [
            vowel(200, "a_low", seconds=0.3, fade_s=0.03).samples,
            silence(0.03, seed=i),
        ]
        start = sum(map(len, parts))
        parts.append(shaped_noise(density, seconds=0.2, rms=0.02, seed=i + 1))
        spans.append((start, start + len(parts[-1])))
        parts.append(silence(0.03, seed=i + 50))
    return np.concatenate(parts), spans


def praat_moments(samples: np.ndarray, rate: int, spans: list[tuple[int, int]]) -> np.ndarray:
    """Return the median over spans of Praat's four moments between 1 and 8 kHz."""
    found = []
    for start, stop in spans:
        spectrum = sound_of(samples[start:stop], rate).to_spectrum()
        call(spectrum, "Filter (pass Hann band)", 1000, 8000, 1)
        found.append(
            [
                call(spectrum, f"Get {name}", 2.0)
                for name in ("centre of gravity", "standard deviation", "skewness", "kurtosis")
            ]
        )
    return np.median(found, axis=0)


def direct_moments(samples: np.ndarray, rate: int, spans: list[tuple[int, int]]) -> np.ndarray:
    """Return the median over spans of the moments of an averaged 25 ms spectrum.

    Kurtosis is the plain fourth moment, so a bell shape gives 3, as in the app.
    """
    size, found = round(0.025 * rate), []
    window = np.hanning(size)
    freqs = np.fft.rfftfreq(size, 1 / rate)
    inside = (freqs >= 1000) & (freqs <= 8000)
    for start, stop in spans:
        starts = range(start, stop - size + 1, size // 2)
        frames = np.array([samples[i : i + size] * window for i in starts])
        power = (np.abs(np.fft.rfft(frames)) ** 2).mean(axis=0)[inside]
        power /= power.sum()
        center = float(freqs[inside] @ power)
        spread = float((freqs[inside] - center) ** 2 @ power) ** 0.5
        scaled = (freqs[inside] - center) / spread
        found.append([center, spread, float(scaled**3 @ power), float(scaled**4 @ power)])
    return np.median(found, axis=0)


def clip_spans(samples: np.ndarray, rate: int) -> list[tuple[int, int]]:
    """Find the clip's hisses: at least 60 ms with most energy above 4 kHz."""
    size, hop = round(0.025 * rate), round(0.01 * rate)
    freqs = np.fft.rfftfreq(size, 1 / rate)
    starts = np.arange(0, len(samples) - size + 1, hop)
    frames = np.array([samples[i : i + size] * np.hanning(size) for i in starts])
    power = np.abs(np.fft.rfft(frames)) ** 2
    high = power[:, freqs >= 4000].sum(axis=1)
    hot = np.flatnonzero((high > 0.5 * power.sum(axis=1)) & (high > high.max() * 1e-3))
    runs = np.split(hot, np.flatnonzero(np.diff(hot) > 1) + 1)
    return [(int(starts[r[0]]), int(starts[r[-1]]) + size) for r in runs if len(r) >= 6]


def sh_density(freqs: np.ndarray) -> np.ndarray:
    """Return a /sh/: a main peak at 3.6 kHz and a weaker one at 6.5 kHz."""
    return peak_density(3600, 700)(freqs) + 0.35 * peak_density(6500, 1200)(freqs)


def moment_truth(density: Density) -> list[float]:
    known = density_moments(density, 1000, 8000)
    return [known["cog"], known["spread"], known["skewness"], known["kurtosis"] + 3]
