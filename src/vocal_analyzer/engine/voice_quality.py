"""Voice-quality feature extraction helpers.

Current source-quality measures use harmonic-amplitude differences with optional
formant correction. They do not model nasal pole-zero effects, so Simpson
(2012) remains an important limitation when interpreting H1/H2-derived values.
"""

from __future__ import annotations

import logging
from math import isfinite, log10, pi
from statistics import median
from typing import Final

import numpy as np
import parselmouth

from vocal_analyzer.models.results import VoiceQualityResult

_MIN_AMPLITUDE = 1e-12
_MIN_SEARCH_RADIUS_HZ = 20.0
_SEARCH_RADIUS_RATIO = 0.25
# Above this median F0, raw H1-H2 stops carrying reliable gender-discrimination
# information (Simpson 2012 nasal/jitter limit) and the corrected pipeline is
# preferred. When no corrected metric is available, raw H1-H2 is suppressed.
HIGH_F0_SUPPRESSION_HZ: Final[float] = 175.0
logger = logging.getLogger(__name__)


def _formant_correction_db(
    harmonic_freq: float,
    formant_freq: float | None,
    bandwidth: float | None,
) -> float:
    """Return the Iseli-Alwan correction for one harmonic/formant pairing."""
    if (
        formant_freq is None
        or bandwidth is None
        or not isfinite(formant_freq)
        or not isfinite(bandwidth)
        or bandwidth <= 0
    ):
        logger.debug(
            "Formant correction skipped: invalid inputs "
            "(formant_freq=%s, bandwidth=%s).",
            formant_freq,
            bandwidth,
        )
        return 0.0
    damping = bandwidth / (2.0 * pi)
    numerator = damping ** 2
    denominator = ((harmonic_freq - formant_freq) ** 2) + numerator
    if denominator <= 0:
        logger.debug(
            "Formant correction skipped: non-positive denominator "
            "(harmonic_freq=%s, formant_freq=%s).",
            harmonic_freq,
            formant_freq,
        )
        return 0.0
    return 10.0 * log10(1.0 + (numerator / denominator))


def _correct_harmonic_amplitude(
    raw_db: float | None,
    harmonic_freq: float,
    formants_and_bandwidths: list[tuple[float | None, float | None]],
) -> float | None:
    """Subtract summed formant corrections from one measured harmonic amplitude.

    Returns None if *raw_db* is None or non-finite.
    """
    if raw_db is None or not isfinite(raw_db):
        return None
    correction_db = sum(
        _formant_correction_db(harmonic_freq, formant_freq, bandwidth)
        for formant_freq, bandwidth in formants_and_bandwidths
    )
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
            if isfinite(
                bandwidth := formant_obj.get_bandwidth_at_time(formant_index, float(time))
            )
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
            if isfinite(
                frequency := formant_obj.get_value_at_time(formant_index, float(time))
            )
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


def extract_spectral_tilt(
    sound: parselmouth.Sound,
    *,
    pitch_median_hz: float,
) -> float | None:
    """Estimate whole-recording H1-H2 spectral tilt in dB from one DFT spectrum.

    Returns ``None`` when the first two harmonics cannot be measured reliably or
    when a Praat/Parselmouth operation fails.
    """
    if not isfinite(pitch_median_hz) or pitch_median_hz <= 0:
        logger.debug(
            "Spectral tilt unavailable: invalid median pitch %.3f Hz.",
            pitch_median_hz,
        )
        return None

    second_harmonic_hz = pitch_median_hz * 2.0
    nyquist_hz = sound.sampling_frequency / 2.0
    if second_harmonic_hz >= nyquist_hz:
        logger.debug(
            "Spectral tilt unavailable: second harmonic %.1f Hz exceeds Nyquist %.1f Hz.",
            second_harmonic_hz,
            nyquist_hz,
        )
        return None

    try:
        spectrum = sound.to_spectrum()
        search_radius_hz = max(_MIN_SEARCH_RADIUS_HZ, pitch_median_hz * _SEARCH_RADIUS_RATIO)
        h1_amplitude_db = _peak_amplitude_db(
            spectrum,
            pitch_median_hz,
            search_radius_hz=search_radius_hz,
            harmonic_label="H1",
        )
        h2_amplitude_db = _peak_amplitude_db(
            spectrum,
            second_harmonic_hz,
            search_radius_hz=search_radius_hz,
            harmonic_label="H2",
        )
        if h1_amplitude_db is None or h2_amplitude_db is None:
            return None
        return round(h1_amplitude_db - h2_amplitude_db, 2)
    except parselmouth.PraatError:
        logger.warning(
            "Spectral tilt unavailable: failed while computing whole-recording H1-H2.",
            exc_info=True,
        )
        return None


def extract_corrected_voice_quality(
    sound: parselmouth.Sound,
    *,
    pitch_median_hz: float,
    formant: parselmouth.Formant | None,
    voiced_times: np.ndarray,
) -> VoiceQualityResult | None:
    """Extract voice-quality measures (raw and, where possible, corrected) from one spectrum."""
    if not isfinite(pitch_median_hz) or pitch_median_hz <= 0:
        logger.debug(
            "Voice quality unavailable: invalid median pitch %.3f Hz.",
            pitch_median_hz,
        )
        return None

    second_harmonic_hz = pitch_median_hz * 2.0
    nyquist_hz = sound.sampling_frequency / 2.0
    if second_harmonic_hz >= nyquist_hz:
        logger.debug(
            "Voice quality unavailable: second harmonic %.1f Hz exceeds Nyquist %.1f Hz.",
            second_harmonic_hz,
            nyquist_hz,
        )
        return None

    try:
        spectrum = sound.to_spectrum()
        search_radius_hz = max(_MIN_SEARCH_RADIUS_HZ, pitch_median_hz * _SEARCH_RADIUS_RATIO)
        raw_h1_amplitude_db = _peak_amplitude_db(
            spectrum,
            pitch_median_hz,
            search_radius_hz=search_radius_hz,
            harmonic_label="H1",
        )
        raw_h2_amplitude_db = _peak_amplitude_db(
            spectrum,
            second_harmonic_hz,
            search_radius_hz=search_radius_hz,
            harmonic_label="H2",
        )
        raw_h1_h2_db = (
            round(raw_h1_amplitude_db - raw_h2_amplitude_db, 2)
            if raw_h1_amplitude_db is not None and raw_h2_amplitude_db is not None
            else None
        )
    except parselmouth.PraatError:
        logger.warning(
            "Voice quality unavailable: spectrum computation failed.",
            exc_info=True,
        )
        return None

    if formant is None or len(voiced_times) == 0:
        if raw_h1_h2_db is None:
            return None
        if pitch_median_hz > HIGH_F0_SUPPRESSION_HZ:
            return VoiceQualityResult(
                raw_h1_h2_db=raw_h1_h2_db,
                raw_h1_h2_suppressed_at_high_f0=True,
            )
        return VoiceQualityResult(
            raw_h1_h2_db=raw_h1_h2_db,
            preferred_metric="raw_h1_h2",
        )

    try:
        f1_median, f2_median, f3_median = _extract_median_formants(formant, voiced_times)
        b1_median, b2_median, b3_median = _extract_median_bandwidths(formant, voiced_times)

        corrected_h1_amplitude_db = _correct_harmonic_amplitude(
            raw_h1_amplitude_db,
            pitch_median_hz,
            [(f1_median, b1_median), (f2_median, b2_median)],
        )
        corrected_h2_amplitude_db = _correct_harmonic_amplitude(
            raw_h2_amplitude_db,
            second_harmonic_hz,
            [(f1_median, b1_median), (f2_median, b2_median)],
        )
        corrected_h1_h2_db = (
            round(corrected_h1_amplitude_db - corrected_h2_amplitude_db, 2)
            if corrected_h1_amplitude_db is not None and corrected_h2_amplitude_db is not None
            else None
        )

        h1_a3_db = None
        if corrected_h1_amplitude_db is not None and f3_median is not None:
            a3_harmonic_number = max(1, round(f3_median / pitch_median_hz))
            a3_harmonic_hz = a3_harmonic_number * pitch_median_hz
            if a3_harmonic_hz < nyquist_hz:
                a3_raw_amplitude_db = _peak_amplitude_db(
                    spectrum,
                    a3_harmonic_hz,
                    search_radius_hz=search_radius_hz,
                    harmonic_label=f"H{a3_harmonic_number}/A3",
                )
                corrected_a3_amplitude_db = _correct_harmonic_amplitude(
                    a3_raw_amplitude_db,
                    a3_harmonic_hz,
                    [
                        (f1_median, b1_median),
                        (f2_median, b2_median),
                        (f3_median, b3_median),
                    ],
                )
                if corrected_a3_amplitude_db is not None:
                    h1_a3_db = round(
                        corrected_h1_amplitude_db - corrected_a3_amplitude_db,
                        2,
                    )

        preferred_metric = None
        if h1_a3_db is not None:
            preferred_metric = "h1_a3"
        elif corrected_h1_h2_db is not None:
            preferred_metric = "corrected_h1_h2"
        elif raw_h1_h2_db is not None and pitch_median_hz <= HIGH_F0_SUPPRESSION_HZ:
            preferred_metric = "raw_h1_h2"

        if preferred_metric is None and raw_h1_h2_db is None:
            return None
        return VoiceQualityResult(
            raw_h1_h2_db=raw_h1_h2_db,
            corrected_h1_h2_db=corrected_h1_h2_db,
            h1_a3_db=h1_a3_db,
            preferred_metric=preferred_metric,
            raw_h1_h2_suppressed_at_high_f0=(
                raw_h1_h2_db is not None
                and preferred_metric is None
                and pitch_median_hz > HIGH_F0_SUPPRESSION_HZ
            ),
        )
    except parselmouth.PraatError:
        logger.warning(
            "Voice quality: correction failed; returning raw H1-H2 only.",
            exc_info=True,
        )
        if raw_h1_h2_db is not None:
            if pitch_median_hz > HIGH_F0_SUPPRESSION_HZ:
                return VoiceQualityResult(
                    raw_h1_h2_db=raw_h1_h2_db,
                    raw_h1_h2_suppressed_at_high_f0=True,
                    correction_failed=True,
                )
            return VoiceQualityResult(
                raw_h1_h2_db=raw_h1_h2_db,
                preferred_metric="raw_h1_h2",
                correction_failed=True,
            )
        return None
