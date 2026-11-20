from __future__ import annotations

import numpy as np
import parselmouth
import pytest

from benchmarks.validation.munson_dolquist_sibilant_band import sibilant_band_moments


def test_full_band_moments_reach_energy_the_16k_path_cannot_see() -> None:
    # Half a second of noise flat from 4 to 16 kHz in a 44.1 kHz recording.
    # Inside 1-8 kHz the 16 kHz path sees only 4-8 kHz, so its center of gravity is
    # near 6 kHz; over 1-22.05 kHz the energy spans 4-16 kHz, centered near 10 kHz.
    rate = 44_100
    rng = np.random.default_rng(7)
    burst = rng.standard_normal(int(0.5 * rate))
    spectrum = np.fft.rfft(burst)
    freqs = np.fft.rfftfreq(len(burst), 1.0 / rate)
    spectrum[(freqs < 4000) | (freqs > 16000)] = 0
    burst = np.fft.irfft(spectrum, len(burst))
    signal = 0.3 * burst / np.max(np.abs(burst))

    moments = sibilant_band_moments(parselmouth.Sound(signal, sampling_frequency=rate))

    assert moments is not None
    assert moments["cog_16k_hz"] == pytest.approx(6000, abs=400)
    assert moments["cog_full_hz"] == pytest.approx(10000, abs=400)
    assert moments["cog_native_hz"] == pytest.approx(10000, abs=400)


def test_wide_band_moments_stop_at_11_khz() -> None:
    # Noise flat from 4 to 16 kHz: over 1-11 kHz only 4-11 kHz counts, centered at 7.5 kHz.
    rate = 44_100
    rng = np.random.default_rng(7)
    burst = rng.standard_normal(int(0.5 * rate))
    spectrum = np.fft.rfft(burst)
    freqs = np.fft.rfftfreq(len(burst), 1.0 / rate)
    spectrum[(freqs < 4000) | (freqs > 16000)] = 0
    burst = np.fft.irfft(spectrum, len(burst))

    moments = sibilant_band_moments(parselmouth.Sound(0.3 * burst / np.max(np.abs(burst)), rate))

    assert moments is not None
    assert moments["cog_wide_hz"] == pytest.approx(7500, abs=400)
