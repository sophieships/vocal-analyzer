"""The LF source: pulse shape, tilt and cycle timing."""

import numpy as np
import pytest

from benchmarks.tube.source import (
    SourceSpec,
    cycle_onsets,
    lf_derivative,
    lf_shape,
    render_source,
)


def _harmonics_db(rd: float) -> np.ndarray:
    phase = (np.arange(8192) + 0.5) / 8192
    spectrum = np.abs(np.fft.rfft(lf_derivative(lf_shape(rd), phase)))
    return 20.0 * np.log10(spectrum[1:11] / spectrum[1])


def test_modal_pulse_timing_follows_the_rd_regressions() -> None:
    # Rd = 1: Ra = 0.038, Rk = 0.342, Rg = 0.342 / (4 * (0.11 / 0.9104 - 0.038)) = 1.03229,
    # tp = 1 / (2 Rg) = 0.48436, te = tp * 1.342 = 0.65001.
    shape = lf_shape(1.0)

    assert shape.tp == pytest.approx(0.48436, abs=1e-4)
    assert shape.te == pytest.approx(0.65001, abs=1e-4)
    assert shape.ta == pytest.approx(0.038)


@pytest.mark.parametrize("rd", [0.3, 1.0, 2.7])
def test_pulse_has_no_net_flow_and_unit_negative_peak_at_closure(rd: float) -> None:
    shape = lf_shape(rd)
    phase = (np.arange(100_000) + 0.5) / 100_000
    derivative = lf_derivative(shape, phase)

    assert abs(derivative.mean()) < 1e-6
    assert lf_derivative(shape, np.array([shape.te]))[0] == pytest.approx(-1.0)
    assert derivative[-1] == pytest.approx(0.0, abs=1e-3)


def test_higher_rd_steepens_the_source_spectrum() -> None:
    pressed, breathy = _harmonics_db(0.6), _harmonics_db(2.0)

    assert pressed[1] - breathy[1] > 10.0
    assert pressed[9] - breathy[9] > 15.0


def test_rd_outside_the_model_range_is_refused() -> None:
    with pytest.raises(ValueError, match="Rd"):
        lf_shape(3.5)


def test_steady_pitch_gives_one_cycle_per_period() -> None:
    onsets, periods = cycle_onsets(lambda _time: 200.0, 1.0, 0.0, np.random.default_rng(0))

    assert len(onsets) == 200
    assert periods == pytest.approx(np.full(200, 0.005))


def test_jitter_sets_the_spread_of_cycle_lengths() -> None:
    _, periods = cycle_onsets(lambda _time: 200.0, 10.0, 1.0, np.random.default_rng(1))

    assert periods.std() / periods.mean() == pytest.approx(0.01, rel=0.1)


def test_rendered_source_repeats_at_the_fundamental() -> None:
    signal = render_source(SourceSpec(rd=1.0), lambda _time: 250.0, 0.5, 48_000)
    spectrum = np.abs(np.fft.rfft(signal[:24_000]))

    assert np.argmax(spectrum) * 2.0 == pytest.approx(250.0)


def test_aspiration_level_is_relative_to_the_voiced_signal() -> None:
    clean = render_source(SourceSpec(seed=4), lambda _time: 150.0, 1.0, 48_000)
    noisy = render_source(SourceSpec(seed=4, aspiration_db=-20.0), lambda _time: 150.0, 1.0, 48_000)
    noise = noisy - clean

    assert 20.0 * np.log10(noise.std() / clean.std()) == pytest.approx(-20.0, abs=0.1)
