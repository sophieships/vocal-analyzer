"""Voice-quality feature extraction helpers."""

from __future__ import annotations

from math import isfinite, log10

import parselmouth

_MIN_AMPLITUDE = 1e-12
_MIN_SEARCH_RADIUS_HZ = 20.0
_SEARCH_RADIUS_RATIO = 0.25


def _peak_amplitude_db(
    spectrum: parselmouth.Spectrum,
    target_frequency_hz: float,
    *,
    search_radius_hz: float,
) -> float | None:
    """Return the strongest local spectral peak near one harmonic in dB."""
    low_frequency_hz = max(
        spectrum.lowest_frequency,
        target_frequency_hz - search_radius_hz,
    )
    high_frequency_hz = min(
        spectrum.highest_frequency,
        target_frequency_hz + search_radius_hz,
    )
    if high_frequency_hz <= low_frequency_hz:
        return None

    low_bin = max(1, round(spectrum.get_bin_number_from_frequency(low_frequency_hz)))
    high_bin = min(
        spectrum.get_number_of_bins(),
        round(spectrum.get_bin_number_from_frequency(high_frequency_hz)),
    )
    if high_bin < low_bin:
        return None

    strongest_amplitude = 0.0
    for bin_number in range(low_bin, high_bin + 1):
        amplitude = abs(spectrum.get_value_in_bin(bin_number))
        if amplitude > strongest_amplitude:
            strongest_amplitude = amplitude

    if strongest_amplitude <= _MIN_AMPLITUDE:
        return None

    return 20.0 * log10(strongest_amplitude)


def extract_spectral_tilt(
    sound: parselmouth.Sound,
    *,
    pitch_median_hz: float,
) -> float | None:
    """Estimate H1-H2 spectral tilt in dB from the recording spectrum.

    Returns ``None`` when the first two harmonics cannot be measured reliably.
    """
    if not isfinite(pitch_median_hz) or pitch_median_hz <= 0:
        return None

    second_harmonic_hz = pitch_median_hz * 2.0
    nyquist_hz = sound.sampling_frequency / 2.0
    if second_harmonic_hz >= nyquist_hz:
        return None

    spectrum = sound.to_spectrum()
    search_radius_hz = max(_MIN_SEARCH_RADIUS_HZ, pitch_median_hz * _SEARCH_RADIUS_RATIO)
    h1_amplitude_db = _peak_amplitude_db(
        spectrum,
        pitch_median_hz,
        search_radius_hz=search_radius_hz,
    )
    h2_amplitude_db = _peak_amplitude_db(
        spectrum,
        second_harmonic_hz,
        search_radius_hz=search_radius_hz,
    )
    if h1_amplitude_db is None or h2_amplitude_db is None:
        return None

    return round(h1_amplitude_db - h2_amplitude_db, 2)
