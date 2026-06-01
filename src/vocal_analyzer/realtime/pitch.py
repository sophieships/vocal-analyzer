"""Pure NumPy realtime F0 and voicing preview estimator."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

import numpy as np

from vocal_analyzer.realtime.models import RealtimeReasonCode

PITCH_PREVIEW_SOURCE: RealtimeReasonCode = "live_preview"


@dataclass(frozen=True)
class PitchEstimate:
    """Preview F0 estimate from a short backend analysis window."""

    f0_hz: float | None
    confidence: float
    voiced: bool
    window_duration_s: float
    source: RealtimeReasonCode = PITCH_PREVIEW_SOURCE


def _require_finite(name: str, value: float) -> float:
    numeric = float(value)
    if not isfinite(numeric):
        raise ValueError(f"{name} must be finite")
    return numeric


def _clamp_confidence(value: float) -> float:
    if not isfinite(value):
        return 0.0
    return min(1.0, max(0.0, value))


def _autocorrelate_nonnegative(samples: np.ndarray) -> np.ndarray:
    fft_size = 1 << ((2 * len(samples) - 1).bit_length())
    spectrum = np.fft.rfft(samples, n=fft_size)
    power = spectrum * np.conjugate(spectrum)
    return np.fft.irfft(power, n=fft_size)[: len(samples)]


def estimate_f0(
    samples: np.ndarray,
    *,
    sample_rate_hz: int,
    pitch_floor_hz: float = 75.0,
    pitch_ceiling_hz: float = 600.0,
    min_confidence: float = 0.30,
    min_rms: float = 1e-4,
) -> PitchEstimate:
    """Estimate preview F0 with FFT-based normalized autocorrelation."""
    if sample_rate_hz <= 0:
        raise ValueError("sample_rate_hz must be positive")
    pitch_floor_hz = _require_finite("pitch_floor_hz", pitch_floor_hz)
    pitch_ceiling_hz = _require_finite("pitch_ceiling_hz", pitch_ceiling_hz)
    min_confidence = _require_finite("min_confidence", min_confidence)
    min_rms = _require_finite("min_rms", min_rms)
    if pitch_floor_hz <= 0 or pitch_ceiling_hz <= 0:
        raise ValueError("pitch bounds must be positive")
    if pitch_floor_hz >= pitch_ceiling_hz:
        raise ValueError("pitch_floor_hz must be lower than pitch_ceiling_hz")
    if not 0 <= min_confidence <= 1:
        raise ValueError("min_confidence must be between 0 and 1")
    if min_rms < 0:
        raise ValueError("min_rms must be non-negative")
    mono = np.asarray(samples, dtype=np.float64)
    if mono.ndim != 1:
        raise ValueError("samples must be a mono 1-D array")
    if not np.all(np.isfinite(mono)):
        raise ValueError("samples must be finite")

    window_duration_s = len(mono) / sample_rate_hz
    if len(mono) < 3:
        return PitchEstimate(None, 0.0, False, window_duration_s)
    mono = mono - float(np.mean(mono))
    rms = float(np.sqrt(np.mean(np.square(mono))))
    if rms <= min_rms:
        return PitchEstimate(None, 0.0, False, window_duration_s)

    min_lag = max(1, int(np.floor(sample_rate_hz / pitch_ceiling_hz)))
    max_lag = min(len(mono) - 2, int(np.ceil(sample_rate_hz / pitch_floor_hz)))
    if max_lag <= min_lag:
        return PitchEstimate(None, 0.0, False, window_duration_s)

    windowed = mono * np.hanning(len(mono))
    autocorr = _autocorrelate_nonnegative(windowed)
    if autocorr[0] <= 0 or not isfinite(float(autocorr[0])):
        return PitchEstimate(None, 0.0, False, window_duration_s)
    normalized = autocorr / autocorr[0]
    search = normalized[min_lag:max_lag + 1]
    if len(search) == 0:
        return PitchEstimate(None, 0.0, False, window_duration_s)

    lag_index = min_lag + int(np.argmax(search))
    confidence = _clamp_confidence(float(normalized[lag_index]))
    lag_estimate = float(lag_index)
    if 1 <= lag_index < len(normalized) - 1:
        denominator = (
            normalized[lag_index - 1]
            - (2.0 * normalized[lag_index])
            + normalized[lag_index + 1]
        )
        if abs(float(denominator)) > 1e-12:
            lag_estimate += float(
                0.5
                * (normalized[lag_index - 1] - normalized[lag_index + 1])
                / denominator
            )

    if confidence < min_confidence:
        return PitchEstimate(None, confidence, False, window_duration_s)

    f0_hz = sample_rate_hz / lag_estimate
    if not pitch_floor_hz <= f0_hz <= pitch_ceiling_hz:
        return PitchEstimate(None, confidence, False, window_duration_s)
    return PitchEstimate(round(float(f0_hz), 2), confidence, True, window_duration_s)
