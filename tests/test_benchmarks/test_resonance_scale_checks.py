"""The manipulations and summaries of the resonance scale checks, on made-up inputs."""

from __future__ import annotations

import math

import numpy as np
import pytest

from benchmarks.resonance_scale.checks import (
    add_noise,
    contiguous_segments,
    high_band_db,
    raise_aperiodicity,
    warp_envelope,
)
from benchmarks.resonance_scale.checks_report import separation, slope, summarize
from vocal_analyzer.engine.resonance_scale import MAX_HARMONICS, HarmonicFrames

RATE = 16000.0
FREQS = np.linspace(0.0, 8000.0, 801)  # 10 Hz per bin


def _peak_envelope(peak_hz: float) -> np.ndarray:
    return np.exp(-(((FREQS - peak_hz) / 100.0) ** 2))[None, :] + 1e-6


@pytest.mark.parametrize(("ratio", "moved_hz"), [(1.10, 1100.0), (0.90, 900.0), (1.00, 1000.0)])
def test_warping_moves_a_spectral_peak_to_ratio_times_its_frequency(ratio, moved_hz):
    warped = warp_envelope(_peak_envelope(1000.0), ratio)

    assert FREQS[np.argmax(warped[0])] == moved_hz


def test_warping_interpolates_in_log_power():
    # At a ratio of 2, output bin 1 reads halfway between input bins 0 and 1: the geometric
    # mean of 1 and 9 is 3; their arithmetic mean would be 5.
    warped = warp_envelope(np.array([[1.0, 9.0, 9.0, 9.0]]), 2.0)

    assert warped[0, 1] == pytest.approx(3.0)


def test_warping_below_one_holds_the_top_value_past_the_band():
    envelope = _peak_envelope(1000.0)
    envelope[0, -1] = 0.5

    warped = warp_envelope(envelope, 0.80)

    # 7,000 Hz reads the source at 8,750 Hz, past the top bin at 8,000 Hz.
    assert warped[0, 700] == pytest.approx(0.5)
    assert warped[0, -1] == pytest.approx(0.5)


def test_raised_aperiodicity_is_multiplied_by_the_gain_and_capped_at_one():
    raised = raise_aperiodicity(np.array([0.001, 0.05, 0.5]), 20.0)

    np.testing.assert_allclose(raised, [0.01, 0.5, 1.0])


def test_added_noise_sits_the_stated_snr_below_the_signal_power():
    signal = np.sin(2 * np.pi * 220.0 * np.arange(16000) / RATE)  # mean power 0.5

    noisy = add_noise(signal, 20.0, np.random.default_rng(0))

    assert np.mean((noisy - signal) ** 2) == pytest.approx(0.005)


def test_contiguous_segments_return_the_requested_frames_in_at_most_m_runs():
    index = contiguous_segments(1000, 4, 301, np.random.default_rng(3))

    assert len(index) == 301
    assert len(np.unique(index)) == 301
    assert index.min() >= 0 and index.max() < 1000
    assert (np.diff(index) > 1).sum() <= 3


def test_high_band_level_is_the_high_mean_minus_the_mid_mean():
    f0 = np.array([200.0, 200.0, 200.0])
    fk = 200.0 * np.arange(1, MAX_HARMONICS + 1)
    mask = np.tile((fk >= 150.0) & (fk <= 5500.0), (3, 1))
    level = np.zeros((3, MAX_HARMONICS), dtype=np.float32)
    level[:, (fk >= 1000.0) & (fk <= 3400.0)] = -10.0
    level[:, fk >= 3600.0] = [[-40.0], [-30.0], [-35.0]]

    assert high_band_db(HarmonicFrames(f0, level, mask)) == pytest.approx(-25.0)


def test_separation_finds_a_zero_error_threshold_when_the_groups_do_not_overlap():
    assert separation([-20.0, -18.0], [-40.0, -35.0]) == (-27.5, 0)


def test_separation_counts_the_errors_of_the_best_threshold_when_they_overlap():
    _threshold, errors = separation([-20.0, -38.0], [-40.0, -35.0])

    assert errors == 1


def _reading(scale: float) -> dict[str, float]:
    return {"scale": scale, "low": scale * 0.99, "high": scale * 1.01}


def _formant_results(exponent: float) -> dict[str, dict]:
    ratios = (0.80, 0.90, 1.00, 1.10, 1.20)
    return {
        speaker: {"original": _reading(base)}
        | {f"formant:{r:.2f}": _reading(base * r**exponent) for r in ratios}
        for speaker, base in (("a", 0.9), ("b", 1.1))
    }


@pytest.mark.parametrize(("exponent", "slope"), [(1.0, 1.0), (0.5, 0.5)])
def test_formant_summary_slope_follows_the_readings(exponent, slope):
    tables = summarize(_formant_results(exponent), ["formant"])["formant"]["tables"]

    (row,) = tables[1]["rows"]
    assert row[0] == 2
    assert row[1:] == pytest.approx([slope, slope, slope])


def test_slope_is_fitted_with_an_intercept():
    # y = 1 + 2x; a line forced through zero would have a slope of 13 / 5 = 2.6.
    assert slope([0.0, 1.0, 2.0], [1.0, 3.0, 5.0]) == pytest.approx(2.0)


def test_formant_summary_counts_intervals_that_cover_the_true_ratio():
    rows = summarize(_formant_results(0.5), ["formant"])["formant"]["tables"][0]["rows"]
    by_ratio = {row[0]: row for row in rows}

    # At half the log change a ratio of 1.10 reads 1.0488; the intervals allow up to
    # 1.0488 · 1.01 / 0.99 = 1.0700, which misses 1.10. A ratio of 0.90 reads 0.9487, down to
    # 0.9487 · 0.99 / 1.01 = 0.9299, which misses 0.90.
    assert by_ratio["1.10"][-1] == 0
    assert by_ratio["0.90"][-1] == 0
    assert by_ratio["1.10"][1] == pytest.approx(100 * math.log(1.10))
    assert by_ratio["1.10"][3] == pytest.approx(50 * math.log(1.10))
    assert summarize(_formant_results(1.0), ["formant"])["formant"]["tables"][0]["rows"][1][-1] == 2
