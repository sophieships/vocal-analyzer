from __future__ import annotations

import numpy as np

from benchmarks.validation import egg_f0

SAMPLE_RATE = 48_000.0


def _synthetic_egg(f0_hz: float, voiced_s: float, silent_s: float) -> np.ndarray:
    """A contact signal that jumps at each closure and decays until the next, then noise."""
    t = np.arange(int(voiced_s * SAMPLE_RATE)) / SAMPLE_RATE
    phase = (t * f0_hz) % 1.0
    voiced = 0.5 * np.exp(-5.0 * phase)
    rng = np.random.default_rng(0)
    silent = 0.001 * rng.standard_normal(int(silent_s * SAMPLE_RATE))
    return np.concatenate([voiced, silent])


def test_cycle_f0_reads_the_median_in_range_cycle_near_each_frame() -> None:
    closures = np.array([0.100, 0.105, 0.110, 0.115, 0.120, 0.400])

    f0 = egg_f0.cycle_f0(closures, np.array([0.110, 0.300, 0.500]))

    # Four 5 ms cycles sit around 0.110 s; the 280 ms gap is longer than a 50 Hz period.
    assert np.allclose(f0, [200.0, 0.0, 0.0])


def test_egg_reference_reads_f0_in_voicing_and_unvoiced_in_silence() -> None:
    egg = _synthetic_egg(200.0, voiced_s=0.6, silent_s=0.4)
    times = np.array([0.1, 0.2, 0.3, 0.4, 0.5, 0.75, 0.85, 0.95])

    labels = egg_f0.egg_reference_f0(egg, SAMPLE_RATE, times)

    assert np.allclose(labels[:5], 200.0, atol=1.0)
    assert labels[5:].tolist() == [0.0, 0.0, 0.0]


def test_egg_reference_picks_the_closure_polarity_from_the_signal() -> None:
    egg = _synthetic_egg(150.0, voiced_s=0.6, silent_s=0.2)
    times = np.array([0.15, 0.3, 0.45])

    assert np.allclose(egg_f0.egg_reference_f0(-egg, SAMPLE_RATE, times), 150.0, atol=1.0)
