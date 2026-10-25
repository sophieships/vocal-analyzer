"""Low-level voice-quality primitives shared by the voice-quality modules.

Harmonic peak picking (from a ``parselmouth.Spectrum`` or an FFT), the Iseli,
Shue & Alwan (2007) formant correction, median formant and bandwidth readers,
and the LTAS spectral-slope fit. :mod:`voice_quality_correction`,
:mod:`voice_quality_perturbation` and :mod:`voice_quality_spectra` import them
from here, and :mod:`voice_quality` imports those three, so the import graph
has no cycle.
"""

from __future__ import annotations

import logging
from math import exp, isfinite, log10, pi, sin
from statistics import median
from typing import Final

import numpy as np
import parselmouth
from parselmouth import praat

_MIN_AMPLITUDE = 1e-12
_MIN_SEARCH_RADIUS_HZ = 20.0
_SEARCH_RADIUS_RATIO = 0.25
logger = logging.getLogger(__name__)


def _formant_correction_db(
    harmonic_freq: float,
    formant_freq: float | None,
    bandwidth: float | None,
    sample_rate_hz: float,
) -> float | None:
    """Return Iseli, Shue & Alwan (2007), Eq. 1, in dB.

    This is the gain of a DC-normalized conjugate-pole resonator at the
    harmonic frequency (doi:10.1121/1.2697522). Returns None when the
    formant/bandwidth pair is missing or non-positive — the F3 term at A3 is
    worth roughly 24 dB, so an incomplete correction has to read as
    unavailable. Sample rate must be finite and positive.
    """
    if not isfinite(sample_rate_hz) or sample_rate_hz <= 0:
        raise ValueError("sample_rate_hz must be finite and positive")
    if (
        formant_freq is None
        or bandwidth is None
        or not isfinite(formant_freq)
        or not isfinite(bandwidth)
        or bandwidth <= 0
    ):
        logger.debug(
            "Formant correction skipped: invalid inputs (formant_freq=%s, bandwidth=%s).",
            formant_freq,
            bandwidth,
        )
        return None
    r = exp(-pi * bandwidth / sample_rate_hz)
    omega = 2.0 * pi * harmonic_freq / sample_rate_hz
    omega_i = 2.0 * pi * formant_freq / sample_rate_hz

    def pole_power(angle: float) -> float:
        # Equivalent to 1 - 2*r*cos(angle) + r*r, without cancellation.
        return (1.0 - r) ** 2 + 4.0 * r * sin(angle / 2.0) ** 2

    return 10.0 * log10(
        pole_power(omega_i) ** 2 / (pole_power(omega + omega_i) * pole_power(omega - omega_i))
    )


def _correct_harmonic_amplitude(
    raw_db: float | None,
    harmonic_freq: float,
    formants_and_bandwidths: list[tuple[float | None, float | None]],
    sample_rate_hz: float,
) -> float | None:
    """Subtract summed formant corrections from one measured harmonic amplitude.

    Returns None if *raw_db* is None or non-finite, or if any formant the
    correction needs lacks a usable bandwidth.
    """
    if raw_db is None or not isfinite(raw_db):
        return None
    correction_db = 0.0
    for formant_freq, bandwidth in formants_and_bandwidths:
        correction = _formant_correction_db(harmonic_freq, formant_freq, bandwidth, sample_rate_hz)
        if correction is None:
            return None
        correction_db += correction
    return round(raw_db - correction_db, 2)


def _extract_median_bandwidths(
    formant_obj: parselmouth.Formant,
    voiced_times: np.ndarray,
) -> tuple[float | None, float | None, float | None]:
    """Return median B1/B2/B3 bandwidths over voiced frames."""

    def _median_bandwidth(formant_index: int) -> float | None:
        values = [
            bandwidth
            for time in voiced_times
            if isfinite(bandwidth := formant_obj.get_bandwidth_at_time(formant_index, float(time)))
            and bandwidth > 0
        ]
        if not values:
            return None
        return round(float(median(values)), 1)

    return (
        _median_bandwidth(1),
        _median_bandwidth(2),
        _median_bandwidth(3),
    )


def _extract_median_formants(
    formant_obj: parselmouth.Formant,
    voiced_times: np.ndarray,
) -> tuple[float | None, float | None, float | None]:
    """Return median F1/F2/F3 frequencies over voiced frames."""

    def _median_formant(formant_index: int) -> float | None:
        values = [
            frequency
            for time in voiced_times
            if isfinite(frequency := formant_obj.get_value_at_time(formant_index, float(time)))
            and frequency > 0
        ]
        if not values:
            return None
        return round(float(median(values)), 1)

    return (
        _median_formant(1),
        _median_formant(2),
        _median_formant(3),
    )


def _peak_amplitude_db(
    spectrum: parselmouth.Spectrum,
    target_frequency_hz: float,
    *,
    search_radius_hz: float,
    harmonic_label: str,
) -> float | None:
    """Return the strongest local bin amplitude near one harmonic in dB."""
    low_frequency_hz = max(
        spectrum.lowest_frequency,
        target_frequency_hz - search_radius_hz,
    )
    high_frequency_hz = min(
        spectrum.highest_frequency,
        target_frequency_hz + search_radius_hz,
    )
    if high_frequency_hz <= low_frequency_hz:
        logger.debug(
            "Spectral tilt unavailable: %s search window is empty around %.1f Hz.",
            harmonic_label,
            target_frequency_hz,
        )
        return None

    low_bin = max(1, round(spectrum.get_bin_number_from_frequency(low_frequency_hz)))
    high_bin = min(
        spectrum.get_number_of_bins(),
        round(spectrum.get_bin_number_from_frequency(high_frequency_hz)),
    )
    if high_bin < low_bin:
        logger.debug(
            "Spectral tilt unavailable: %s bin window collapsed around %.1f Hz.",
            harmonic_label,
            target_frequency_hz,
        )
        return None

    strongest_amplitude = 0.0
    for bin_number in range(low_bin, high_bin + 1):
        amplitude = abs(spectrum.get_value_in_bin(bin_number))
        if amplitude > strongest_amplitude:
            strongest_amplitude = amplitude

    if strongest_amplitude <= _MIN_AMPLITUDE:
        logger.debug(
            "Spectral tilt unavailable: no usable %s amplitude near %.1f Hz.",
            harmonic_label,
            target_frequency_hz,
        )
        return None

    return 20.0 * log10(strongest_amplitude)


def _peak_amplitude_db_from_fft(
    magnitudes: np.ndarray,
    freqs: np.ndarray,
    target_hz: float,
    search_radius_hz: float,
) -> float | None:
    """Return strongest amplitude near *target_hz* in dB from an FFT magnitude array.

    Numpy equivalent of ``_peak_amplitude_db`` that operates on pre-computed
    FFT outputs rather than a ``parselmouth.Spectrum``.
    """
    mask = (freqs >= target_hz - search_radius_hz) & (freqs <= target_hz + search_radius_hz)
    if not np.any(mask):
        return None
    peak = float(np.max(magnitudes[mask]))
    if peak <= _MIN_AMPLITUDE:
        return None
    return 20.0 * log10(peak)


# ── LTAS spectral slope ───────────────────────────────────────────────
_SLOPE_LOW_HZ: Final[float] = 100.0
_SLOPE_HIGH_HZ: Final[float] = 5000.0
_MIN_SLOPE_BINS: Final[int] = 10

# Refuse to fit a slope when more than this fraction of the in-band LTAS
# bins fail to read — a sparse sample biases the regression and the
# value is no longer representative of the spectrum.
_MAX_SLOPE_BIN_DROP_RATIO: Final[float] = 0.2


def _ltas_spectral_slope(ltas: parselmouth.Data, nyquist_hz: float) -> float | None:
    high_hz = min(_SLOPE_HIGH_HZ, nyquist_hz)
    if high_hz <= _SLOPE_LOW_HZ:
        return None
    try:
        n_bins = int(praat.call(ltas, "Get number of bins"))
    except parselmouth.PraatError:
        logger.warning("LTAS slope: Get number of bins failed.", exc_info=True)
        return None

    freqs: list[float] = []
    values: list[float] = []
    in_band_bins = 0
    dropped_bins = 0
    for bin_index in range(1, n_bins + 1):
        try:
            freq_hz = float(praat.call(ltas, "Get frequency from bin number", bin_index))
        except parselmouth.PraatError:
            continue
        if not isfinite(freq_hz):
            continue
        if freq_hz < _SLOPE_LOW_HZ or freq_hz > high_hz:
            continue
        in_band_bins += 1
        try:
            value_db = float(praat.call(ltas, "Get value in bin", bin_index))
        except parselmouth.PraatError:
            dropped_bins += 1
            continue
        if not isfinite(value_db):
            dropped_bins += 1
            continue
        freqs.append(freq_hz)
        values.append(value_db)

    if in_band_bins > 0 and (dropped_bins / in_band_bins) > _MAX_SLOPE_BIN_DROP_RATIO:
        logger.warning(
            "LTAS slope: %d/%d in-band bins unreadable; refusing fit.",
            dropped_bins,
            in_band_bins,
        )
        return None

    if len(freqs) < _MIN_SLOPE_BINS:
        return None

    log2_freqs = np.log2(np.asarray(freqs))
    db_values = np.asarray(values)
    slope, _intercept = np.polyfit(log2_freqs, db_values, 1)
    if not isfinite(slope):
        return None
    return round(float(slope), 2)
