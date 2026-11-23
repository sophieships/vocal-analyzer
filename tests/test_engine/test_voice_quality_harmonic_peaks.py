"""Raw H1-H2 is read from the harmonic peaks of a real spectrum.

The test sounds last one second at 16384 Hz, so the spectrum has 1 Hz bins and
200 Hz and 400 Hz fall exactly on bins. H1-H2 is then 20 log10(a1 / a2).
"""

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine.voice_quality import extract_corrected_voice_quality

SAMPLE_RATE_HZ = 16384


def _raw_only(samples: np.ndarray, pitch_median_hz: float):
    return extract_corrected_voice_quality(
        parselmouth.Sound(samples, sampling_frequency=SAMPLE_RATE_HZ),
        pitch_median_hz=pitch_median_hz,
        formant=None,
        voiced_times=np.array([]),
    )


def _two_tone(h2_amplitude: float) -> np.ndarray:
    t = np.arange(SAMPLE_RATE_HZ) / SAMPLE_RATE_HZ
    return np.sin(2 * np.pi * 200 * t) + h2_amplitude * np.sin(2 * np.pi * 400 * t)


# 20 log10(2) = 6.02 dB and 20 log10(4) = 12.04 dB. A 210 Hz pitch estimate still
# finds the 200 Hz and 400 Hz peaks: the search radius is max(20, 0.25 * 210) =
# 52.5 Hz around 210 Hz and 420 Hz.
@pytest.mark.parametrize(
    ("h2_amplitude", "pitch_median_hz", "expected_db"),
    [(0.5, 200.0, 6.02), (0.25, 200.0, 12.04), (0.5, 210.0, 6.02)],
)
def test_raw_h1_h2_is_the_harmonic_amplitude_ratio(h2_amplitude, pitch_median_hz, expected_db):
    result = _raw_only(_two_tone(h2_amplitude), pitch_median_hz)

    assert result is not None
    assert result.raw_h1_h2_db == expected_db


def test_silence_has_no_raw_h1_h2():
    assert _raw_only(np.zeros(SAMPLE_RATE_HZ), 200.0) is None
