"""Signals and reference measurements behind `live_numbers.py`.

The live analyzer is fed the same samples as the saved analysis, in 20 ms chunks as the
browser sends them, so a gap between the two comes from the method and not from the audio.
"""

from __future__ import annotations

from functools import cache
from itertools import pairwise

import librosa
import numpy as np
from app_numbers import sound_of
from parselmouth.praat import call
from voices import VOWELS, glide, resonance_gain, shaped_noise, vowel

from vocal_analyzer.realtime.core_analyzer import CoreStreamingAnalyzer
from vocal_analyzer.realtime.models import RealtimeConfig, RealtimePacket

RATE = 16_000
CHUNK_S = 0.02
# Practice ignores the first voiced packet after a gap (createVoicingGate in practice-logic.ts).
ONSET_PACKETS = 2
# Ten vowel targets of one tract. The fit needs varied sounds, so the formants move between them.
TARGETS = (
    *(VOWELS[name][0] for name in ("a_low", "i_low", "u_low", "neutral_long")),
    (530.0, 1840.0, 2480.0, 3500.0, 4500.0),
    (660.0, 1720.0, 2410.0, 3450.0, 4500.0),
    (570.0, 840.0, 2410.0, 3350.0, 4500.0),
    (490.0, 1350.0, 1690.0, 3300.0, 4500.0),
    (390.0, 1990.0, 2550.0, 3500.0, 4500.0),
    (440.0, 1020.0, 2240.0, 3300.0, 4500.0),
)
BANDWIDTHS = (70.0, 90.0, 120.0, 150.0, 200.0)


def decibels(ratio: float) -> float:
    return float(10 * np.log10(ratio))


def live_packets(samples: np.ndarray, rate: int) -> list[RealtimePacket]:
    """Return the packets Practice counts: voiced, and past the onset gate."""
    config = RealtimeConfig(sample_rate_hz=rate, enabled_metrics=("levels", "pitch", "resonance"))
    analyzer = CoreStreamingAnalyzer(config)
    size = round(rate * CHUNK_S)
    data = np.asarray(samples, dtype=np.float32)
    counted, run = [], 0
    for start in range(0, len(data), size):
        chunk = data[start : start + size]
        for packet in analyzer.accept_samples(chunk, sample_rate_hz=rate, timestamp_s=start / rate):
            run = run + 1 if packet.frame.voiced else 0
            if run >= ONSET_PACKETS and packet.frame.f0_hz is not None:
                counted.append(packet)
    return counted


def live_pitch(packets: list[RealtimePacket]) -> np.ndarray:
    """Return the pitch samples Practice keeps, which leave out ambiguous frames."""
    return np.array(
        [p.frame.f0_hz for p in packets if "pitch_ambiguous" not in p.frame.reasons], dtype=float
    )


def live_dispersion(packets: list[RealtimePacket]) -> float | None:
    values = [
        p.resonance.formant_dispersion_hz
        for p in packets
        if p.resonance and p.resonance.formant_dispersion_hz
    ]
    return float(np.median(values)) if values else None


def praat_pitch(samples: np.ndarray, rate: int) -> np.ndarray:
    pitch = sound_of(samples, rate).to_pitch_ac(pitch_floor=60.0, pitch_ceiling=600.0)
    track = pitch.selected_array["frequency"]
    return track[track > 0]


def praat_formants(samples: np.ndarray, rate: int, ceiling_hz: float = 5000.0) -> np.ndarray:
    """Return Praat's median F1 to F4 over the frames it calls voiced."""
    sound = sound_of(samples, rate)
    pitch = sound.to_pitch_ac(pitch_floor=60.0, pitch_ceiling=600.0)
    burg = sound.to_formant_burg(maximum_formant=ceiling_hz)
    times = pitch.xs()[pitch.selected_array["frequency"] > 0]
    rows = np.array([[burg.get_value_at_time(k, t) for k in range(1, 5)] for t in times])
    return np.nanmedian(rows, axis=0)


def pyin_pitch(samples: np.ndarray, rate: int) -> np.ndarray:
    track, voiced, _ = librosa.pyin(
        np.asarray(samples, dtype=float), fmin=60, fmax=600, sr=rate, frame_length=1024
    )
    return track[voiced]


def harmonic_envelope_spacing(samples: np.ndarray, rate: int, f0: float) -> float:
    """Return (F3 - F1) / 2 from the three strongest separated peaks of the harmonic levels.

    The levels are read from one long FFT at each harmonic. A parabola through a peak and its
    neighbors places it between harmonics.
    """
    n = len(samples)
    spectrum = np.abs(np.fft.rfft(samples * np.hanning(n)))
    count = int(3200 // f0)
    level = np.array(
        [
            20 * np.log10(spectrum[round(k * f0 * n / rate) - 2 :][:5].max())
            for k in range(1, count + 2)
        ]
    )
    level += 6 * np.log2(np.arange(1, count + 2))
    peaks = []
    for i in range(1, count):
        left, mid, right = level[i - 1 : i + 2]
        if mid > left and mid >= right:
            peaks.append((i + 1 + 0.5 * (left - right) / (left - 2 * mid + right)) * f0)
    return float((peaks[2] - peaks[0]) / 2) if len(peaks) >= 3 else float("nan")


@cache
def passage(
    factor: float = 1.0, f0: float = 180.0, tilt: float = -6.0, snr_db: float | None = None
) -> np.ndarray:
    """Return 13 gliding syllables whose formants are the targets times ``factor``."""
    order = (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 1, 0, 3, 2)
    rng = np.random.default_rng(1)
    n = round(0.45 * RATE)
    grid = np.arange(0, n + 1, RATE // 100)
    step = np.clip((grid / n - 0.25) / 0.5, 0, 1)[:, None]
    fade = np.minimum(1.0, np.arange(n) / (0.02 * RATE))
    parts = []
    for i, (a, b) in enumerate(pairwise(order)):
        formants = factor * (np.array(TARGETS[a]) * (1 - step) + np.array(TARGETS[b]) * step)
        start, end = (1.15, 0.88) if i % 2 else (0.9, 1.08)
        contour = glide(f0 * start, f0 * end, 0.45, RATE)
        phase = 2 * np.pi * np.cumsum(contour) / RATE
        harmonics = np.arange(1, int(0.47 * RATE // contour.min()) + 1)
        gains = np.array(
            [
                resonance_gain(harmonics * contour[min(int(g), n - 1)], tuple(f), BANDWIDTHS)
                for g, f in zip(grid, formants, strict=True)
            ]
        ) * 10 ** (tilt * np.log2(harmonics) / 20)
        x = np.zeros(n)
        for k, gain in zip(harmonics, gains.T, strict=True):
            level = np.interp(np.arange(n), grid, gain.real) + 1j * np.interp(
                np.arange(n), grid, gain.imag
            )
            x += np.where(k * contour < 0.47 * RATE, np.real(level * np.exp(1j * k * phase)), 0.0)
        x *= fade * fade[::-1]
        parts += [0.05 * x / np.sqrt(np.mean(x**2)), np.zeros(round(0.08 * RATE))]
    joined = np.concatenate(parts)
    floor = 1e-5 if snr_db is None else 0.05 * 10 ** (-snr_db / 20)
    return joined + rng.standard_normal(len(joined)) * floor


def _log_envelope(samples: np.ndarray, axis: np.ndarray) -> np.ndarray:
    """Return the long-term level in dB on a log-frequency axis, without its straight-line tilt."""
    # An 8 ms window blurs the harmonics, so the envelope and not the pitch is compared.
    size = 128
    frames = np.lib.stride_tricks.sliding_window_view(samples, size)[::160] * np.hanning(size)
    power = np.mean(np.abs(np.fft.rfft(frames, 1024)) ** 2, axis=0)
    level = np.interp(np.exp(axis), np.fft.rfftfreq(1024, 1 / RATE), 10 * np.log10(power))
    return level - np.polyval(np.polyfit(axis, level, 1), axis)


def envelope_shift(samples: np.ndarray, base: np.ndarray) -> float:
    """Return the factor that slides one long-term envelope onto another."""
    low, high, reach = np.log(400.0), np.log(4200.0), np.log(1.3)
    wide = np.linspace(low - reach, high + reach, 1200)
    inner = np.linspace(low, high, 600)
    a, b = _log_envelope(samples, wide), _log_envelope(base, wide)
    shifts = np.linspace(-reach, reach, 401)
    fixed = np.interp(inner, wide, b)
    match = [np.corrcoef(np.interp(inner + s, wide, a), fixed)[0, 1] for s in shifts]
    return float(np.exp(shifts[int(np.argmax(match))]))


def talk(
    pause_s: float, snr_db: float | None, *, consonants: bool, rate: int = RATE
) -> tuple[np.ndarray, np.ndarray]:
    """Return six gliding vowels and a mask of the voiced samples.

    ``consonants`` adds hiss 10 dB under the vowels after each one, as an /s/ does.
    """
    parts, mask = [], []
    for i, name in enumerate(("a_low", "i_low", "u_low", "neutral_long", "a_low", "i_low")):
        voiced = vowel(glide(200.0, 165.0, 0.5, rate), name, rate=rate, fade_s=0.02).samples
        extra = [np.zeros(round(pause_s * rate))]
        if consonants:
            hiss = shaped_noise(
                lambda f: np.exp(-(((f - 6000) / 1500) ** 2)),
                seconds=0.12,
                rms=0.05 * 10 ** (-10 / 20),
                rate=rate,
                seed=i,
            )
            extra.insert(0, hiss)
        rest = np.concatenate(extra)
        parts += [voiced, rest]
        mask += [np.ones(len(voiced), bool), np.zeros(len(rest), bool)]
    x, voiced_mask = np.concatenate(parts), np.concatenate(mask)
    if snr_db is not None:
        level = np.sqrt(np.mean(x[voiced_mask] ** 2)) * 10 ** (-snr_db / 20)
        x = x + level * np.random.default_rng(3).standard_normal(len(x))
    return x, voiced_mask


def praat_snr(samples: np.ndarray, rate: int) -> float | None:
    """Return the level of voiced frames above the 10th percentile of the other frames."""
    sound = sound_of(samples, rate)
    if sound.duration < 0.2:
        return None
    contour = sound.to_intensity(minimum_pitch=100.0, subtract_mean=False)
    pitch = sound.to_pitch_ac(pitch_floor=60.0, pitch_ceiling=600.0)
    voiced = np.array([(pitch.get_value_at_time(t) or 0) > 0 for t in contour.xs()])
    level = contour.values[0]
    if voiced.sum() < 5 or (~voiced).sum() < 5:
        return None
    floor = float(np.percentile(level[~voiced], 10))
    # Praat writes -300 dB for exact zeros, which is not a noise level.
    return decibels(float(np.mean(10 ** (level[voiced] / 10)))) - floor if floor > -100 else None


def highest_bands(samples: np.ndarray, rate: int) -> tuple[float, float]:
    """Return the top 100 Hz band within 80 dB of the strongest, from Praat and from numpy."""
    ltas = call(sound_of(samples, rate), "To Ltas", 100.0)
    count = int(call(ltas, "Get number of bins"))
    level = np.array([call(ltas, "Get value in bin", i + 1) for i in range(count)])
    praat = 100.0 * float(np.nonzero(level > level.max() - 80)[0][-1] + 1)
    power = np.abs(np.fft.rfft(samples)) ** 2
    index = (np.fft.rfftfreq(len(samples), 1 / rate) // 100).astype(int)
    bands = np.bincount(index, power)[: rate // 200]
    return praat, 100.0 * float(np.nonzero(bands > bands.max() * 1e-8)[0][-1] + 1)
