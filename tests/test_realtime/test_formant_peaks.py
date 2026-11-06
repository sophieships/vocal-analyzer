"""Tests for the live LPC peak filter's unit and the frame diagnostics."""

import numpy as np
import pytest

from tests.helpers.streaming_audio import deterministic_noise, silence
from vocal_analyzer.realtime import formant_peaks
from vocal_analyzer.realtime.formant_peaks import (
    NARROW_PEAK_FILTER,
    SHIPPED_PEAK_FILTER,
    PeakFilter,
    inspect_frame_formants,
)


def test_pole_bandwidth_is_the_poles_minus_3_db_width():
    """The peak filter's bandwidth unit is the pole's -3 dB width: sweep a two-pole resonator's
    power response and read the width off the curve. For r = 0.98 at 16 kHz the width is
    -16000 ln(0.98) / pi = 102.9 Hz; the old code reported half of that."""
    rate = 16_000
    root = 0.98 * np.exp(2j * np.pi * 1_000.0 / rate)
    hz = np.linspace(800.0, 1_200.0, 400_001)
    z = np.exp(-2j * np.pi * hz / rate)
    power = 1.0 / np.abs((1 - root * z) * (1 - np.conj(root) * z)) ** 2
    above_half_power = hz[power >= power.max() / 2]
    measured = above_half_power[-1] - above_half_power[0]

    assert measured == pytest.approx(102.9, abs=1.5)
    assert formant_peaks._pole_bandwidth_hz(root, rate) == pytest.approx(measured, abs=1.5)


def test_peak_filter_bounds_are_strict_in_pole_bandwidth():
    """The shipped bounds are 80 and 2400 Hz of pole bandwidth (the old 40..1200 half-widths),
    strict at both ends; the frequency floor and the ceiling are strict too."""
    assert SHIPPED_PEAK_FILTER.verdict(1_000.0, 80.0, 5_500.0) == "bandwidth_below_floor"
    assert SHIPPED_PEAK_FILTER.verdict(1_000.0, 80.01, 5_500.0) == "accepted"
    assert SHIPPED_PEAK_FILTER.verdict(1_000.0, 2_399.9, 5_500.0) == "accepted"
    assert SHIPPED_PEAK_FILTER.verdict(1_000.0, 2_400.0, 5_500.0) == "bandwidth_above_cap"
    assert SHIPPED_PEAK_FILTER.verdict(90.0, 500.0, 5_500.0) == "below_frequency_floor"
    assert SHIPPED_PEAK_FILTER.verdict(5_500.0, 500.0, 5_500.0) == "above_formant_ceiling"
    assert NARROW_PEAK_FILTER.verdict(1_000.0, 0.5, 5_500.0) == "accepted"
    assert NARROW_PEAK_FILTER.verdict(1_000.0, 800.0, 5_500.0) == "bandwidth_above_cap"
    with pytest.raises(ValueError, match="max_bandwidth_hz"):
        PeakFilter("inverted", min_bandwidth_hz=100.0, max_bandwidth_hz=100.0)


def test_frame_diagnostics_name_why_a_frame_gave_no_formants():
    silent = silence(sample_rate_hz=16_000, duration_s=0.030).samples
    noisy = deterministic_noise(sample_rate_hz=16_000, duration_s=0.030, amplitude=0.1).samples

    quiet = inspect_frame_formants(silent, sample_rate_hz=16_000)
    assert quiet.outcome == "below_level"
    assert quiet.candidates == () and quiet.formants_hz is None and quiet.lpc_order == 0

    unvoiced = inspect_frame_formants(noisy, sample_rate_hz=16_000)
    assert unvoiced.outcome == "unvoiced" and not unvoiced.voiced
    assert unvoiced.formants_hz is None
    # The poles are still listed, so a missing estimate can be told from a wrong one.
    assert len(unvoiced.candidates) >= 3
    assert all(c.frequency_hz > 0 for c in unvoiced.candidates)
