"""Reference measurements behind `quality_numbers.py`.

Each one is computed by Praat or by direct numpy code written from the published formulas.
The known values follow from the parameters of the synthetic vowels.
"""

from __future__ import annotations

import numpy as np
import parselmouth
from app_numbers import sound_of
from parselmouth.praat import call
from scipy.signal import resample_poly
from voices import RATE, Voice, resonance_gain

from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.perception.features import export_feature_vector
from vocal_analyzer.perception.pvqd_voice_quality import load_pvqd_voice_quality_artifact

APP_RATE = 16_000
PITCH_BAND = (90.0, 255.0)  # Bottom of the masculine band to the top of the feminine band.
TILT_BAND = (-6.0, 10.0)
Triple = tuple[float, float, float]


def _pole_db(freq: float, formant: float, bandwidth: float, rate: float = APP_RATE) -> float:
    """Return one resonance's gain, normalized at 0 Hz (Iseli, Shue and Alwan, 2007)."""
    r = np.exp(-np.pi * bandwidth / rate)
    w, center = 2 * np.pi * freq / rate, 2 * np.pi * formant / rate
    top = (1 + r * r - 2 * r * np.cos(center)) ** 2
    low, high = (1 + r * r - 2 * r * np.cos(w + s * center) for s in (-1, 1))
    return float(10 * np.log10(top / (low * high)))


def _corrected(levels: Triple, f0: float, formants: list[float], widths: list[float]) -> Triple:
    """Return raw H1-H2, H1*-H2* and H1*-A3* from three harmonic levels in dB."""
    third = max(1, round(formants[2] / f0))
    stars = [
        level - sum(_pole_db(k * f0, formants[i], widths[i]) for i in range(count))
        for level, k, count in zip(levels, (1, 2, third), (2, 2, 3), strict=True)
    ]
    return levels[0] - levels[1], stars[0] - stars[1], stars[0] - stars[2]


def true_harmonics(voice: Voice, f0: float) -> Triple:
    """Return the differences left when the true F1 to F3 are divided out of the vowel.

    The steady part is the analog transfer function, so this uses the same analog poles.
    F4 and above stay in A3, as they do in every published H1*-A3*.
    """
    formants, widths = voice.truth["formants"], voice.truth["bandwidths"]
    tilt = float(voice.truth["tilt_db_per_octave"])
    third = max(1, round(formants[2] / f0))
    level = {}
    for k in {1, 2, third}:
        whole = resonance_gain(np.array([k * f0]), formants, widths)[0]
        level[k] = tilt * np.log2(k) + 20 * np.log10(abs(whole))

    def pole(k: int, count: int) -> float:
        s, gain = 2j * np.pi * k * f0, 1.0
        for f, b in zip(formants[:count], widths[:count], strict=True):
            p = -np.pi * b + 2j * np.pi * f
            gain *= abs(abs(p) ** 2 / ((s - p) * (s - np.conj(p))))
        return 20 * np.log10(gain)

    h1 = level[1] - pole(1, 2)
    return (
        level[1] - level[2],
        h1 - (level[2] - pole(2, 2)),
        h1 - (level[third] - pole(third, 3)),
    )


def _voiced(pitch: parselmouth.Pitch) -> np.ndarray:
    values = pitch.selected_array["frequency"]
    return values[values > 0]


def frame_harmonics(samples: np.ndarray, rate: int, *, praat: bool) -> Triple:
    """Return median differences over short frames, each at its own pitch.

    Short frames matter: over a whole recording a moving pitch spreads harmonic k over k
    times as many Hz as the first, so its peak drops for a reason unrelated to the voice.
    Praat supplies pitch and formants both times; ``praat`` picks who takes the spectrum.
    """
    sound = sound_of(samples, rate)
    if rate != APP_RATE:
        sound = sound.resample(APP_RATE)
    x = sound.values[0]
    pitch = sound.to_pitch(0.01, 60, 600)
    tracks = sound.to_formant_burg(0.01, 5, 5500 if np.nanmedian(_voiced(pitch)) > 150 else 5000)
    times = [t for t in pitch.xs() if np.isfinite(pitch.get_value_at_time(t))]
    rows = []
    for t in times[:: max(1, len(times) // 60)]:
        f0 = pitch.get_value_at_time(t)
        formants = [tracks.get_value_at_time(i, t) for i in (1, 2, 3)]
        widths = [tracks.get_bandwidth_at_time(i, t) for i in (1, 2, 3)]
        length = round(4 / f0 * APP_RATE)
        start = round(t * APP_RATE) - length // 2
        inside = start >= 0 and start + length <= len(x)
        if not inside or not np.all(np.isfinite(formants + widths)):
            continue
        if praat:
            edges = (start / APP_RATE, (start + length) / APP_RATE)
            part = sound.extract_part(*edges, parselmouth.WindowShape.HANNING, 1.0, False)
            padded = np.pad(part.values[0], (0, 8192 - part.n_samples))
            power = np.hypot(*sound_of(padded, APP_RATE).to_spectrum().values)
        else:
            power = np.abs(np.fft.rfft(x[start : start + length] * np.hanning(length), 8192))
        step = APP_RATE / 8192
        third = max(1, round(formants[2] / f0))
        levels = []
        for k in (1, 2, third):
            low, high = round((k - 0.2) * f0 / step), round((k + 0.2) * f0 / step)
            levels.append(20 * np.log10(power[low : high + 1].max() + 1e-15))
        rows.append(_corrected((levels[0], levels[1], levels[2]), f0, formants, widths))
    middle = np.median(rows, axis=0)
    return float(middle[0]), float(middle[1]), float(middle[2])


def band_hnr(hnr_db: float, rate: int) -> float:
    """Return the true HNR below 8 kHz, the band the app keeps.

    The noise is white up to half the original rate, so resampling removes part of it. The
    voice has almost no power above 8 kHz.
    """
    return hnr_db + 10 * np.log10(max(rate, APP_RATE) / APP_RATE)


def fitted_hnr(samples: np.ndarray, rate: int) -> float:
    """Return HNR below 8 kHz from a least-squares harmonic fit to three-period frames.

    What the harmonics cannot explain is noise. The residual is scaled up for the fitted
    parameters, which absorb their share of the noise.
    """
    sound = sound_of(samples, rate)
    x = (sound.resample(APP_RATE) if rate != APP_RATE else sound).values[0]
    pitch = sound_of(x, APP_RATE).to_pitch(0.01, 60, 600)
    times = [t for t in pitch.xs() if np.isfinite(pitch.get_value_at_time(t))]
    ratios = []
    for t in times[:: max(1, len(times) // 25)]:
        f0 = pitch.get_value_at_time(t)
        length = round(3 / f0 * APP_RATE)
        start = round(t * APP_RATE) - length // 2
        if start < 0 or start + length > len(x):
            continue
        frame = x[start : start + length]
        harmonics = np.arange(int(7990 / f0) + 1)
        angle = 2 * np.pi * f0 / APP_RATE * np.outer(np.arange(length), harmonics)
        basis = np.hstack([np.cos(angle), np.sin(angle[:, 1:])])
        fit = basis @ np.linalg.lstsq(basis, frame, rcond=None)[0]
        noise = np.sum((frame - fit) ** 2) / (length - basis.shape[1])
        ratios.append(10 * np.log10(max(np.mean(frame**2) / noise - 1, 1e-3)))
    return float(np.mean(ratios))


def praat_hnr(samples: np.ndarray, rate: int) -> float:
    """Return the mean of Praat's cross-correlation harmonicity over its voiced frames."""
    track = call(sound_of(samples, rate), "To Harmonicity (cc)", 0.01, 75, 0.1, 1.0).values
    return float(track[track != -200].mean())


def praat_cpps(samples: np.ndarray, rate: int) -> float:
    """Return CPPS with the settings of Maryn and Weenink (2015)."""
    cepstrogram = call(sound_of(samples, rate), "To PowerCepstrogram", 60, 0.002, 5000, 50)
    fit = ("parabolic", 0.001, 0, "Straight", "Robust")
    return float(call(cepstrogram, "Get CPPS", "no", 0.01, 0.001, 60, 330, 0.05, *fit))


def direct_cpps(samples: np.ndarray, rate: int) -> float:
    """Return CPPS in numpy with a straight trend line, as Hillenbrand and Houde (1996) define it.

    The steps are a 0.1 s Gaussian window every 2 ms, the power cepstrum, averages over 10 ms
    and 1 ms, then the peak's height over a line fitted to the smoothed cepstrum in dB.
    """
    x = resample_poly(samples, 10_000 // np.gcd(10_000, rate), rate // np.gcd(10_000, rate))
    x = np.append(x[0], x[1:] - np.exp(-2 * np.pi * 50 / 10_000) * x[:-1])
    window = np.exp(-48 * ((np.arange(1000) + 0.5) / 1001 - 0.5) ** 2)
    frames = np.lib.stride_tricks.sliding_window_view(x, 1000)[::20]
    frames = (frames - frames.mean(axis=1, keepdims=True)) * window
    logs = np.log(np.abs(np.fft.rfft(frames, 1024)) ** 2 + 1e-300)
    power = np.fft.irfft(logs, 1024)[:, :513] ** 2
    ones = np.ones(5)
    count = np.convolve(np.ones(len(power)), ones, "same")[:, None]
    power = np.apply_along_axis(np.convolve, 0, power, ones, "same") / count
    level = 10 * np.log10(
        np.apply_along_axis(np.convolve, 1, power, np.ones(11) / 11, "same") + 1e-30
    )
    quefrency = np.arange(513) / 10_000
    use = slice(10, 513)
    half = (513 - 10) // 2
    slopes = (level[:, 10 + half : 10 + 2 * half] - level[:, 10 : 10 + half]) / (half / 10_000)
    slope = np.median(slopes, axis=1, keepdims=True)
    base = np.median(level[:, use] - slope * quefrency[use], axis=1)
    search = slice(31, 167)
    at = level[:, search].argmax(axis=1)
    peak = level[:, search].max(axis=1)
    return float(np.mean(peak - base - slope[:, 0] * quefrency[search][at]))


def coherence(pitch: float, tilt: float) -> float:
    """Return one minus the distance between the two band positions, each held to 0 to 1."""
    places = [
        min(1.0, max(0.0, (value - low) / (high - low)))
        for value, (low, high) in ((pitch, PITCH_BAND), (tilt, TILT_BAND))
    ]
    return 1 - abs(places[0] - places[1])


def model_severity(result: AnalysisResult) -> float | None:
    """Return the severity rating by applying the stored linear model by hand."""
    artifact = load_pvqd_voice_quality_artifact()
    if artifact is None:
        return None
    model = artifact.model
    values = export_feature_vector(result).as_array()
    values = np.where(np.isfinite(values), values, model.imputation_values)
    row = model.target_names.index("cape_v_severity")
    score = model.intercepts[row] + np.dot(model.coefficients[row], values)
    return float(np.clip(score, 0, 100))


def moving_pitch(center_hz: float, semitones: float, seconds: float = 3.0) -> np.ndarray:
    """Return a pitch that rises and falls once a second by up to ``semitones``."""
    time = np.arange(round(seconds * RATE)) / RATE
    return center_hz * 2 ** (semitones * np.sin(2 * np.pi * time) / 12)
