"""Experimental live resonance/formant preview estimates."""

from __future__ import annotations

from math import isfinite, log, pi

import numpy as np

from vocal_analyzer.realtime.models import RealtimeReasonCode, RealtimeResonanceEstimate
from vocal_analyzer.realtime.pitch import estimate_f0

MIN_RESONANCE_WINDOW_S = 0.120
FRAME_DURATION_S = 0.030
HOP_DURATION_S = 0.020
DEFAULT_FORMANT_CEILING_HZ = 5_500.0


def estimate_live_resonance(
    samples: np.ndarray,
    *,
    sample_rate_hz: int,
    formant_ceiling_hz: float = DEFAULT_FORMANT_CEILING_HZ,
    min_voiced_frames: int = 3,
    min_rms: float = 1e-4,
) -> RealtimeResonanceEstimate:
    """Return experimental live resonance values from a trailing voiced window.

    ``min_rms`` is the voicing level gate (linear RMS) shared with the pitch
    estimator, so low-level periodic room noise cannot produce formant rows.
    """
    if isinstance(sample_rate_hz, bool) or not isinstance(sample_rate_hz, int):
        raise ValueError("sample_rate_hz must be an integer")
    if sample_rate_hz <= 0:
        raise ValueError("sample_rate_hz must be positive")
    if not isfinite(formant_ceiling_hz) or formant_ceiling_hz <= 0:
        raise ValueError("formant_ceiling_hz must be finite and positive")
    if not isfinite(min_rms) or min_rms < 0:
        raise ValueError("min_rms must be finite and non-negative")
    if (
        isinstance(min_voiced_frames, bool)
        or not isinstance(min_voiced_frames, int)
        or min_voiced_frames <= 0
    ):
        raise ValueError("min_voiced_frames must be a positive integer")
    mono = np.asarray(samples, dtype=np.float64)
    if mono.ndim != 1:
        raise ValueError("samples must be a mono 1-D array")
    if not np.all(np.isfinite(mono)):
        raise ValueError("samples must be finite")
    if len(mono) / sample_rate_hz < MIN_RESONANCE_WINDOW_S:
        return _unavailable("warming_up")

    frame_size = max(1, round(FRAME_DURATION_S * sample_rate_hz))
    hop_size = max(1, round(HOP_DURATION_S * sample_rate_hz))
    if len(mono) < frame_size:
        return _unavailable("warming_up")

    formant_rows: list[tuple[float, float, float]] = []
    for start in range(0, len(mono) - frame_size + 1, hop_size):
        frame = mono[start : start + frame_size]
        pitch = estimate_f0(frame, sample_rate_hz=sample_rate_hz, min_rms=min_rms)
        if not pitch.voiced or pitch.confidence < 0.30:
            continue
        formants = _estimate_frame_formants(
            frame,
            sample_rate_hz=sample_rate_hz,
            formant_ceiling_hz=formant_ceiling_hz,
            min_rms=min_rms,
        )
        if formants is not None:
            formant_rows.append(formants)

    if len(formant_rows) < min_voiced_frames:
        return _unavailable("insufficient_voiced_frames")

    values = np.asarray(formant_rows, dtype=np.float64)
    f1, f2, f3 = (float(v) for v in np.median(values, axis=0))
    if not (90.0 < f1 < f2 < f3 < formant_ceiling_hz):
        return _unavailable("insufficient_signal")
    dispersion = _formant_dispersion(f1, f2, f3)
    return RealtimeResonanceEstimate(
        confidence="low",
        reasons=("experimental", "trailing_window"),
        f1_median_hz=round(f1, 1),
        f2_median_hz=round(f2, 1),
        f3_median_hz=round(f3, 1),
        formant_dispersion_hz=round(dispersion, 1),
    )


def _estimate_frame_formants(
    frame: np.ndarray,
    *,
    sample_rate_hz: int,
    formant_ceiling_hz: float,
    min_rms: float = 1e-4,
) -> tuple[float, float, float] | None:
    centered = frame - float(np.mean(frame))
    if float(np.sqrt(np.mean(np.square(centered)))) <= max(min_rms, 1e-4):
        return None
    emphasized = np.append(centered[0], centered[1:] - (0.97 * centered[:-1]))
    windowed = emphasized * np.hamming(len(emphasized))
    order = min(max(8, sample_rate_hz // 1_000 + 2), len(windowed) // 2 - 1)
    if order < 3:
        return None
    coeffs = _lpc_coefficients(windowed, order)
    if coeffs is None:
        return None
    roots = np.roots(coeffs)
    candidates: list[float] = []
    for root in roots:
        if np.imag(root) <= 0:
            continue
        frequency_hz = float(np.angle(root) * sample_rate_hz / (2.0 * pi))
        bandwidth_hz = -0.5 * sample_rate_hz * log(abs(root)) / pi
        if 90.0 < frequency_hz < formant_ceiling_hz and 40.0 < bandwidth_hz < 1_200.0:
            candidates.append(frequency_hz)
    candidates = sorted(candidates)
    if len(candidates) < 3:
        return None
    return candidates[0], candidates[1], candidates[2]


def _lpc_coefficients(samples: np.ndarray, order: int) -> np.ndarray | None:
    autocorr = np.correlate(samples, samples, mode="full")[len(samples) - 1 : len(samples) + order]
    if len(autocorr) <= order or autocorr[0] <= 0:
        return None
    error = float(autocorr[0])
    coeffs = np.zeros(order + 1, dtype=np.float64)
    coeffs[0] = 1.0
    for index in range(1, order + 1):
        acc = float(autocorr[index] + np.dot(coeffs[1:index], autocorr[index - 1 : 0 : -1]))
        reflection = -acc / error
        if not isfinite(reflection) or abs(reflection) >= 1.0:
            return None
        previous = coeffs.copy()
        coeffs[index] = reflection
        coeffs[1:index] = previous[1:index] + reflection * previous[index - 1 : 0 : -1]
        error *= 1.0 - (reflection * reflection)
        if error <= 1e-12 or not isfinite(error):
            return None
    return coeffs


def _formant_dispersion(f1: float, f2: float, f3: float) -> float:
    indices = np.array([1.0, 2.0, 3.0], dtype=np.float64)
    values = np.array([f1, f2, f3], dtype=np.float64)
    slope, _intercept = np.polyfit(indices, values, deg=1)
    return float(slope)


def _unavailable(reason: RealtimeReasonCode) -> RealtimeResonanceEstimate:
    return RealtimeResonanceEstimate(confidence="unavailable", reasons=(reason,))
