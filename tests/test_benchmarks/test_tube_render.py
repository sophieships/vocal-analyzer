"""Tube renders carry the tract's transfer function and report its resonances."""

import numpy as np
import pytest

from benchmarks.tube.render import TAIL_S, render
from benchmarks.tube.shapes import SHAPES, tract
from benchmarks.tube.source import SourceSpec, lf_derivative, lf_shape
from benchmarks.tube.tract import resonances, transfer_function


def _harmonic_amplitudes(samples: np.ndarray, rate: int, f0: float, count: int) -> np.ndarray:
    index = np.arange(len(samples))
    return np.array(
        [
            2.0 * abs(np.mean(samples * np.exp(-2j * np.pi * k * f0 * index / rate)))
            for k in range(1, count + 1)
        ]
    )


def test_static_render_harmonics_equal_source_spectrum_times_transfer_function() -> None:
    f0 = 300.0
    shape_tract = tract(SHAPES["a"], 14.0)
    rendered = render(lambda _time: shape_tract, lambda _time: f0, SourceSpec(rd=1.0), 1.0)
    rate = rendered.sample_rate_hz
    steady = rendered.samples[int(0.3 * rate) : int(0.7 * rate)]
    phase = (np.arange(4096) + 0.5) / 4096
    source = np.abs(np.fft.rfft(lf_derivative(lf_shape(1.0), phase)))[1:16]
    expected = source * np.abs(transfer_function(shape_tract, f0 * np.arange(1, 16)))

    measured = _harmonic_amplitudes(steady, rate, f0, 15)

    deviation_db = 20.0 * np.log10((measured / measured[0]) / (expected / expected[0]))
    assert np.max(np.abs(deviation_db)) < 0.1


def test_render_reports_the_resonances_of_the_tract_in_each_frame() -> None:
    shape_tract = tract(SHAPES["i"], 17.5)
    rendered = render(lambda _time: shape_tract, lambda _time: 120.0, SourceSpec(), 0.3)

    assert rendered.frame_resonances[10] == resonances(shape_tract, max_frequency_hz=6_500.0)
    assert len(rendered.samples) == round((0.3 + TAIL_S) * 48_000)
    assert np.max(np.abs(rendered.samples)) == pytest.approx(0.5)


def test_a_tract_that_changes_mid_render_is_filtered_by_each_shape_in_turn() -> None:
    first, second = tract(SHAPES["a"], 15.5), tract(SHAPES["i"], 15.5)
    f0 = 200.0

    def harmonics(tract_at: object, start_s: float) -> np.ndarray:
        rendered = render(tract_at, lambda _time: f0, SourceSpec(), 1.0)  # type: ignore[arg-type]
        rate = rendered.sample_rate_hz
        steady = rendered.samples[int(start_s * rate) : int((start_s + 0.2) * rate)]
        amplitudes = _harmonic_amplitudes(steady, rate, f0, 12)
        return 20.0 * np.log10(amplitudes / amplitudes[0])

    moving = lambda time: first if time < 0.5 else second  # noqa: E731

    assert harmonics(moving, 0.2) == pytest.approx(harmonics(lambda _time: first, 0.2), abs=0.05)
    assert harmonics(moving, 0.7) == pytest.approx(harmonics(lambda _time: second, 0.7), abs=0.05)
