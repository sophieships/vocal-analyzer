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


def test_pole_bandwidth_matches_the_minus_3_db_width_of_a_narrow_pole():
    """The peak filter's bandwidth unit is the conventional pole bandwidth, which for a narrow
    isolated pole is close to its -3 dB width: sweep a two-pole resonator's power response and
    read the width off the curve. For r = 0.98 at 16 kHz the width is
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


@pytest.mark.parametrize("peak_filter", [SHIPPED_PEAK_FILTER, NARROW_PEAK_FILTER])
@pytest.mark.parametrize(
    ("frequency_hz", "bandwidth_hz"),
    [
        (1_000.0, float("nan")),
        (1_000.0, float("inf")),
        (float("nan"), 500.0),
        (float("-inf"), 500.0),
    ],
)
def test_peak_filter_rejects_a_pole_that_is_not_finite(peak_filter, frequency_hz, bandwidth_hz):
    """NaN compares false against every bound, so without its own check a NaN bandwidth at a
    valid frequency would fall through every rejection to "accepted"."""
    assert peak_filter.verdict(frequency_hz, bandwidth_hz, 5_500.0) == "non_finite"


@pytest.mark.parametrize("samples", [0, 1, 37])
def test_frame_diagnostics_refuse_a_frame_too_short_for_the_lpc_order(samples):
    """At 16 kHz the fit is order 18, which needs 38 samples; a shorter frame would be fitted
    at a lower order than the live path uses."""
    frame = np.sin(np.linspace(0.0, 20.0, samples))
    with pytest.raises(ValueError, match="at least 38 samples at 16000 Hz"):
        inspect_frame_formants(frame, sample_rate_hz=16_000)


def test_frame_diagnostics_refuse_a_frame_that_is_not_1d_or_has_no_rate():
    with pytest.raises(ValueError, match="1-D"):
        inspect_frame_formants(np.zeros((2, 480)), sample_rate_hz=16_000)
    with pytest.raises(ValueError, match="sample_rate_hz"):
        inspect_frame_formants(np.zeros(480), sample_rate_hz=0)


def test_frame_diagnostics_fit_the_full_order_at_the_shortest_accepted_frame():
    frame = np.sin(2 * np.pi * 440.0 * np.arange(38) / 16_000) + 0.01 * np.arange(38)
    diagnostics = inspect_frame_formants(frame, sample_rate_hz=16_000)
    assert diagnostics.frame_samples == 38
    assert diagnostics.lpc_order == 18
