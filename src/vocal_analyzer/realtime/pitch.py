"""Pure NumPy realtime F0 and voicing preview estimator."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

import numpy as np

from vocal_analyzer.realtime.models import RealtimeReasonCode

PITCH_PREVIEW_SOURCE: RealtimeReasonCode = "live_preview"

# Continuity prior against octave flips. On frames where a higher harmonic
# momentarily dominates the fundamental (voicing onsets, some vowel
# transitions), the global autocorrelation maximum sits at a FRACTION of the
# true period and the estimate jumps an octave (or more) for a stretch of
# frames — a sustained spike on every live consumer. Voice pitch is continuous
# at a 20 ms cadence (even a deliberate octave glide moves ~7% per frame), so
# when a peak near the PREVIOUS frame's period is nearly as strong as the
# global maximum, the near-prior peak is taken as the true period and wins.
#
# The near-tie cannot tell every genuine change apart on a single frame. A
# jump to an unrelated pitch does get through at once: the prior window then
# holds no local maximum at all (only flanks of peaks outside it) and the
# prior stands down. But a genuine octave-UP jump leaves a real peak at the
# old period — every periodic signal peaks at twice its period — so the
# near-tie keeps passing forever. The caller must therefore bound how long
# the prior may keep overriding the frame's own strongest period
# (``PitchEstimate.prior_override`` reports each override; see
# ``analyzer.PITCH_PRIOR_MAX_OVERRIDE_S`` for the release rule).
CONTINUITY_LAG_WINDOW = 0.25  # search ± this fraction around the prior period
CONTINUITY_PREFERENCE = 0.75  # prior peak must be at least this share of the max

# When a bounded continuity hold expires at an apparent octave-up jump, odd
# harmonics of the lower candidate provide independent evidence that the
# upper candidate is only a dominant H2.  A power fraction alone mistakes
# broadband noise for a weak fundamental; requiring both a material combined
# odd share and a prominent band at the lower fundamental keeps a noisy
# genuine upper note free to release. These conservative gates separate the
# synthetic H2 and genuine-octave fixtures by more than an order of magnitude.
LOWER_OCTAVE_MIN_ODD_POWER_FRACTION = 1e-3
LOWER_OCTAVE_MIN_FUNDAMENTAL_PROMINENCE = 20.0
LOWER_OCTAVE_MAX_HARMONIC = 8


@dataclass(frozen=True)
class PitchEstimate:
    """Preview F0 estimate from a short backend analysis window."""

    f0_hz: float | None
    confidence: float
    voiced: bool
    window_duration_s: float
    source: RealtimeReasonCode = PITCH_PREVIEW_SOURCE
    # True when continuity/spectral conflict makes this F0 unsafe to score.
    # The estimator sets it when the prior displaced the strongest period;
    # streaming orchestration may preserve it on a free release while lower
    # spectral evidence still disputes that reading.
    prior_override: bool = False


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


# A sibilant frame whose normalized autocorrelation at the known pitch period
# reaches this value is treated as voiced. Measured bands (16/44.1/48 kHz,
# 85/180/340 Hz): pure vowels ~1.0; pure frication |r| <= 0.17 (sigma ~0.06,
# so 0.25 sits >= 4 sigma above the noise floor); VOICED frication (/z/-like
# mixes where the 80 ms window stays confidently voiced) spans ~0.29-0.97
# depending on the voice/frication power ratio. 0.5 split that last band and
# let heavy voiced frication through as sibilant candidates; 0.25 vetoes it
# while leaving fully-fricative transition frames (r ~ 0) admitted.
FRAME_PERIODICITY_VOICED_THRESHOLD = 0.25


def frame_periodicity_at(
    frame: np.ndarray,
    *,
    sample_rate_hz: int,
    f0_hz: float,
) -> float:
    """Normalized autocorrelation of ``frame`` at the period of ``f0_hz``.

    A targeted single-lag check, not a pitch detector: given a candidate F0
    from a longer analysis window, it reports how periodic this short frame
    itself is at that period (~1 for voiced speech, ~0 for frication/noise).
    Returns 0.0 when the frame is shorter than one period.
    """
    samples = np.asarray(frame, dtype=np.float64)
    lag = round(sample_rate_hz / f0_hz)
    if lag <= 0 or lag >= len(samples):
        return 0.0
    head, tail = samples[:-lag], samples[lag:]
    denominator = float(np.sqrt(np.dot(head, head) * np.dot(tail, tail)))
    if denominator <= 0.0:
        return 0.0
    return float(np.dot(head, tail) / denominator)


def has_lower_octave_spectral_support(
    samples: np.ndarray,
    *,
    sample_rate_hz: int,
    lower_f0_hz: float,
) -> bool:
    """Return whether odd-harmonic energy supports a lower F0 candidate.

    This is deliberately narrower than a second pitch estimator.  It answers
    only the ambiguity presented by an autocorrelation candidate and its
    octave: a true lower fundamental contributes energy at odd multiples of
    ``lower_f0_hz``; a genuine upper-octave note contributes at the even
    multiples instead.  The caller invokes it only after the continuity hold
    budget expires. A streaming caller may then recheck only subsequent frames
    in that sustained disputed run; ordinary packets pay no extra FFT cost.
    """
    # Inputs come from the analyzer's own pitch pipeline (the same buffer just
    # passed through estimate_f0, an estimate it produced), so this helper
    # asserts no input contracts of its own.
    mono = np.asarray(samples, dtype=np.float64)
    if len(mono) < 3:
        return False

    centered = mono - float(np.mean(mono))
    power = np.square(np.abs(np.fft.rfft(centered * np.hanning(len(centered)))))
    if not np.any(power[1:] > 0):
        return False
    frequencies = np.fft.rfftfreq(len(centered), d=1.0 / sample_rate_hz)
    bin_width_hz = sample_rate_hz / len(centered)
    band_half_width_hz = max(1.5 * bin_width_hz, 0.04 * lower_f0_hz)
    noise_power = float(np.median(power[1:]))

    harmonic_power: list[float] = []
    for harmonic in range(1, LOWER_OCTAVE_MAX_HARMONIC + 1):
        band = np.abs(frequencies - harmonic * lower_f0_hz) <= band_half_width_hz
        harmonic_power.append(float(np.sum(power[band])))

    total_power = sum(harmonic_power)
    if total_power <= 0:
        return False
    odd_power = sum(harmonic_power[index] for index in range(0, LOWER_OCTAVE_MAX_HARMONIC, 2))
    odd_fraction = odd_power / total_power
    fundamental_bins = int(
        np.count_nonzero(np.abs(frequencies - lower_f0_hz) <= band_half_width_hz)
    )
    fundamental_prominence = harmonic_power[0] / max(
        np.finfo(np.float64).tiny,
        noise_power * fundamental_bins,
    )
    return (
        odd_fraction >= LOWER_OCTAVE_MIN_ODD_POWER_FRACTION
        and fundamental_prominence >= LOWER_OCTAVE_MIN_FUNDAMENTAL_PROMINENCE
    )


def _prefer_prior_lag(
    normalized: np.ndarray,
    lag_index: int,
    *,
    prior_lag: float,
    min_lag: int,
    max_lag: int,
    min_confidence: float,
) -> int:
    """De-octave a candidate lag using the previous frame's period.

    Returns the strongest lag near ``prior_lag`` when it is a near-tie with the
    global maximum (see CONTINUITY_* above); otherwise the global ``lag_index``
    stands. A stale/wrong prior escapes on the same rule: the true peak then
    dominates the prior neighbourhood's, failing the near-tie test.
    """
    lo = max(min_lag, int(np.floor(prior_lag * (1.0 - CONTINUITY_LAG_WINDOW))))
    hi = min(max_lag, int(np.ceil(prior_lag * (1.0 + CONTINUITY_LAG_WINDOW))))
    if lo > hi or lo <= lag_index <= hi:
        return lag_index
    # Only a true local maximum may stand in for the prior period. The raw
    # argmax of the window is often a *flank* of a peak just outside it (a
    # nearby genuine pitch change leaves no peak inside the window at all),
    # and a flank's height says nothing about a period — near-ties measured
    # on flanks kept the prior in charge of frames it had no claim to.
    segment = normalized[lo : hi + 1]
    peaks = np.flatnonzero(
        (segment >= normalized[lo - 1 : hi]) & (segment >= normalized[lo + 1 : hi + 2])
    )
    if len(peaks) == 0:
        return lag_index
    prior_index = lo + int(peaks[np.argmax(segment[peaks])])
    prior_value = float(normalized[prior_index])
    if prior_value < min_confidence:
        return lag_index
    if prior_value >= CONTINUITY_PREFERENCE * float(normalized[lag_index]):
        return prior_index
    return lag_index


def estimate_f0(
    samples: np.ndarray,
    *,
    sample_rate_hz: int,
    pitch_floor_hz: float = 75.0,
    pitch_ceiling_hz: float = 600.0,
    min_confidence: float = 0.30,
    min_rms: float = 1e-4,
    previous_f0_hz: float | None = None,
) -> PitchEstimate:
    """Estimate preview F0 with FFT-based normalized autocorrelation.

    ``previous_f0_hz`` (the last voiced estimate, when the caller streams
    frames) engages the octave-flip continuity prior; ``None`` estimates the
    frame in isolation, exactly as before.
    """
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
    search = normalized[min_lag : max_lag + 1]
    if len(search) == 0:
        return PitchEstimate(None, 0.0, False, window_duration_s)

    # A boundary flank can exceed the real period peak in a short window.
    # Rank local maxima only; no peak means no in-range periodic evidence.
    peaks = np.flatnonzero(
        (search >= normalized[min_lag - 1 : max_lag])
        & (search >= normalized[min_lag + 1 : max_lag + 2])
    )
    if len(peaks) == 0:
        return PitchEstimate(None, 0.0, False, window_duration_s)
    lag_index = min_lag + int(peaks[np.argmax(search[peaks])])
    # A stronger shorter-period peak above the ceiling must not be aliased
    # to its second or third period inside the allowed range.
    shorter = normalized[1:min_lag]
    shorter_peaks = np.flatnonzero(
        (shorter >= normalized[: min_lag - 1]) & (shorter >= normalized[2 : min_lag + 1])
    )
    if len(shorter_peaks) and np.max(shorter[shorter_peaks]) > max(0.8, normalized[lag_index]):
        return PitchEstimate(None, 0.0, False, window_duration_s)
    prior_override = False
    if previous_f0_hz is not None and isfinite(previous_f0_hz) and previous_f0_hz > 0:
        preferred = _prefer_prior_lag(
            normalized,
            lag_index,
            prior_lag=sample_rate_hz / previous_f0_hz,
            min_lag=min_lag,
            max_lag=max_lag,
            min_confidence=min_confidence,
        )
        prior_override = preferred != lag_index
        lag_index = preferred
    # Rank peaks with the tapered autocorrelation (preserving its preference
    # for the first period), but remove Hann overlap attenuation from voicing
    # confidence. Otherwise 2-3-period windows penalize low voices by design.
    window_corr = _autocorrelate_nonnegative(np.hanning(len(mono)))
    confidence = _clamp_confidence(
        float(normalized[lag_index] * window_corr[0] / window_corr[lag_index])
    )
    lag_estimate = float(lag_index)
    if 1 <= lag_index < len(normalized) - 1:
        denominator = (
            normalized[lag_index - 1] - (2.0 * normalized[lag_index]) + normalized[lag_index + 1]
        )
        if abs(float(denominator)) > 1e-12:
            lag_estimate += float(
                0.5 * (normalized[lag_index - 1] - normalized[lag_index + 1]) / denominator
            )

    if lag_estimate > len(mono) / 3:
        # With fewer than three periods, taper bias also shifts the peak.
        # Refine locally using overlap-normalized, untapered correlation;
        # include out-of-range neighbours so a sub-floor voice is rejected.
        lo = max(1, int(lag_estimate * 0.9))
        hi = min(len(mono) - 2, int(lag_estimate * 1.1) + 1)
        correlations = np.array([
            frame_periodicity_at(mono, sample_rate_hz=sample_rate_hz,
                                 f0_hz=sample_rate_hz / lag)
            for lag in range(lo, hi + 1)
        ])
        index = int(np.argmax(correlations))
        lag_estimate = float(lo + index)
        if 0 < index < len(correlations) - 1:
            left, middle, right = correlations[index - 1:index + 2]
            denominator = left - 2 * middle + right
            if abs(denominator) > 1e-12:
                lag_estimate += float(0.5 * (left - right) / denominator)

    if confidence < min_confidence:
        return PitchEstimate(
            None, confidence, False, window_duration_s, prior_override=prior_override
        )

    f0_hz = sample_rate_hz / lag_estimate
    # Parabolic sub-sample refinement has hundredth-Hz error at the floor
    # in a 30 ms window. Admit only that numerical boundary uncertainty.
    boundary_tolerance_hz = 0.02
    if not (
        pitch_floor_hz - boundary_tolerance_hz <= f0_hz <= pitch_ceiling_hz + boundary_tolerance_hz
    ):
        return PitchEstimate(
            None, confidence, False, window_duration_s, prior_override=prior_override
        )
    return PitchEstimate(
        round(float(np.clip(f0_hz, pitch_floor_hz, pitch_ceiling_hz)), 2),
        confidence, True, window_duration_s, prior_override=prior_override
    )
