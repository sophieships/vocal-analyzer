"""Live voice-quality proxy metrics for realtime previews."""

from __future__ import annotations

from math import isfinite

import numpy as np

from vocal_analyzer.realtime.models import RealtimeQualityEstimate, RealtimeReasonCode
from vocal_analyzer.realtime.pitch import estimate_f0

MIN_QUALITY_WINDOW_S = 0.080
DEFAULT_PERIODICITY_FLOOR = 0.25
BRIGHTNESS_SPLIT_HZ = 2_000.0


def estimate_live_quality(
    samples: np.ndarray,
    *,
    sample_rate_hz: int,
    min_window_s: float = MIN_QUALITY_WINDOW_S,
    periodicity_floor: float = DEFAULT_PERIODICITY_FLOOR,
) -> RealtimeQualityEstimate:
    """Return live proxy values, not final voice-quality measurements."""
    if isinstance(sample_rate_hz, bool) or not isinstance(sample_rate_hz, int):
        raise ValueError("sample_rate_hz must be an integer")
    if sample_rate_hz <= 0:
        raise ValueError("sample_rate_hz must be positive")
    if not isfinite(min_window_s) or min_window_s <= 0:
        raise ValueError("min_window_s must be finite and positive")
    if not isfinite(periodicity_floor) or not 0.0 <= periodicity_floor <= 1.0:
        raise ValueError("periodicity_floor must be between 0.0 and 1.0")

    mono = np.asarray(samples, dtype=np.float64)
    if mono.ndim != 1:
        raise ValueError("samples must be a mono 1-D array")
    if not np.all(np.isfinite(mono)):
        raise ValueError("samples must be finite")
    if len(mono) / sample_rate_hz < min_window_s:
        return _unavailable("warming_up")

    centered = mono - float(np.mean(mono))
    rms = float(np.sqrt(np.mean(np.square(centered)))) if len(centered) else 0.0
    if rms <= 1e-4:
        return _unavailable("insufficient_signal")

    pitch = estimate_f0(centered, sample_rate_hz=sample_rate_hz, min_confidence=0.0)
    periodicity = pitch.confidence
    if periodicity < periodicity_floor:
        return _unavailable("low_snr")

    brightness, slope = _spectral_proxies(centered, sample_rate_hz)
    if brightness is None or slope is None:
        return _unavailable("insufficient_signal")
    return RealtimeQualityEstimate(
        confidence="moderate" if periodicity >= 0.60 else "low",
        reasons=("live_preview", "experimental"),
        periodicity=round(periodicity, 3),
        brightness=round(brightness, 3),
        spectral_slope_db_per_octave=round(slope, 3),
    )


def _spectral_proxies(
    samples: np.ndarray,
    sample_rate_hz: int,
) -> tuple[float | None, float | None]:
    windowed = samples * np.hanning(len(samples))
    power = np.square(np.abs(np.fft.rfft(windowed)))
    freqs = np.fft.rfftfreq(len(windowed), d=1.0 / sample_rate_hz)
    valid = (freqs > 80.0) & np.isfinite(power) & (power > 0)
    if not np.any(valid):
        return None, None
    total_power = float(np.sum(power[valid]))
    if total_power <= 0 or not isfinite(total_power):
        return None, None
    brightness = float(np.sum(power[valid & (freqs >= BRIGHTNESS_SPLIT_HZ)]) / total_power)

    fit_freqs = freqs[valid]
    fit_power_db = 10.0 * np.log10(power[valid])
    if len(fit_freqs) < 2:
        return brightness, None
    slope, _intercept = np.polyfit(np.log2(fit_freqs), fit_power_db, deg=1)
    if not isfinite(float(slope)):
        return brightness, None
    return brightness, float(slope)


def _unavailable(reason: RealtimeReasonCode) -> RealtimeQualityEstimate:
    return RealtimeQualityEstimate(confidence="unavailable", reasons=(reason,))
