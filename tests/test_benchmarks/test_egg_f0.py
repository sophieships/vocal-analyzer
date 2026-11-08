from __future__ import annotations

import numpy as np

from benchmarks.validation import egg_f0

SAMPLE_RATE = 50_000.0


def _synthetic_egg(f0_hz: float, voiced_s: float, silent_s: float) -> np.ndarray:
    """Contact that jumps at each closure (t = k / f0), decays, opens, then noise.

    A 3 Hz sway stands in for larynx-height drift.
    """
    t = np.arange(int(voiced_s * SAMPLE_RATE)) / SAMPLE_RATE
    phase = (t * f0_hz) % 1.0
    closed = np.exp(-4.0 * phase)
    opening = np.exp(-2.4) * (1.0 - (phase - 0.6) / 0.4)
    voiced = 0.5 * np.where(phase < 0.6, closed, opening) + 0.15 * np.sin(2 * np.pi * 3.0 * t)
    rng = np.random.default_rng(0)
    silent = 0.001 * rng.standard_normal(int(silent_s * SAMPLE_RATE))
    return np.concatenate([voiced + 0.001 * rng.standard_normal(t.size), silent])


def test_cycle_f0_reads_the_median_in_range_cycle_near_each_frame() -> None:
    closures = np.array([0.100, 0.105, 0.110, 0.115, 0.120, 0.400])

    f0 = egg_f0.cycle_f0(closures, np.array([0.110, 0.300, 0.500]))

    # Four 5 ms cycles sit around 0.110 s; the 280 ms gap is longer than a 50 Hz period.
    assert np.allclose(f0, [200.0, 0.0, 0.0])


def test_egg_reference_reads_f0_in_voicing_and_unvoiced_in_silence() -> None:
    egg = _synthetic_egg(200.0, voiced_s=0.6, silent_s=0.4)
    times = np.array([0.1, 0.2, 0.3, 0.4, 0.5, 0.75, 0.85, 0.95])

    reference = egg_f0.egg_reference(egg, SAMPLE_RATE, times)

    assert np.allclose(reference.f0_hz[:5], 200.0, atol=1.0)
    assert reference.f0_hz[5:].tolist() == [0.0, 0.0, 0.0]


def test_egg_reference_reads_arbitrary_frame_times() -> None:
    egg = _synthetic_egg(130.0, voiced_s=0.6, silent_s=0.0)
    times = np.array([0.1037, 0.2219, 0.3402, 0.4588])

    reference = egg_f0.egg_reference(egg, SAMPLE_RATE, times)

    assert reference.times_s.tolist() == times.tolist()
    assert np.allclose(reference.f0_hz, 130.0, atol=1.0)


def test_egg_reference_reads_a_fundamental_above_600_hz() -> None:
    egg = _synthetic_egg(1000.0, voiced_s=0.6, silent_s=0.0)

    reference = egg_f0.egg_reference(egg, SAMPLE_RATE, np.array([0.15, 0.3, 0.45]))

    assert np.allclose(reference.f0_hz, 1000.0, atol=10.0)


def test_inverted_egg_reads_the_same_f0_and_closures() -> None:
    egg = _synthetic_egg(150.0, voiced_s=0.6, silent_s=0.2)
    times = np.array([0.15, 0.3, 0.45])

    upright = egg_f0.egg_reference(egg, SAMPLE_RATE, times)
    inverted = egg_f0.egg_reference(-egg, SAMPLE_RATE, times)

    assert (upright.polarity, inverted.polarity) == (1, -1)
    assert np.allclose(inverted.f0_hz, 150.0, atol=1.0)
    assert np.allclose(inverted.closure_times_s, upright.closure_times_s)


def test_closure_instants_fall_on_the_closures() -> None:
    egg = _synthetic_egg(125.0, voiced_s=0.6, silent_s=0.0)

    closures = egg_f0.closure_instants(-egg, SAMPLE_RATE)

    # The contact jumps at k / 125 Hz = k * 8 ms; skip the filter's edge cycles.
    interior = closures[(closures > 0.05) & (closures < 0.55)]
    expected = np.arange(7, 69) * 0.008
    assert interior.size == expected.size
    assert np.max(np.abs(interior - expected)) < 0.0001
