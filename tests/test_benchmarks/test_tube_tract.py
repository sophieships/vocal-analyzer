"""The tube model's resonances against closed-form acoustics."""

import numpy as np
import pytest

from benchmarks.tube.shapes import SHAPES, Shape, area_function, blend, tract
from benchmarks.tube.tract import LOSSLESS, Tract, resonances, transfer_function


def _uniform(length_cm: float, area_cm2: float = 3.0, **options: object) -> Tract:
    sections = 40
    return Tract(tuple([length_cm / sections] * sections), tuple([area_cm2] * sections), **options)


def _frequencies(tract_: Tract, limit_hz: float = 4_000.0) -> list[float]:
    return [item.frequency_hz for item in resonances(tract_, max_frequency_hz=limit_hz)]


def test_lossless_uniform_tube_resonates_at_odd_quarter_wavelengths() -> None:
    found = resonances(_uniform(17.5, losses=LOSSLESS, radiates=False), max_frequency_hz=4_000.0)

    assert [item.frequency_hz for item in found] == pytest.approx(
        [500.0, 1500.0, 2500.0, 3500.0], rel=1e-4
    )
    assert max(item.bandwidth_hz for item in found) < 0.01


def test_shortening_a_lossless_tube_raises_every_resonance_in_proportion() -> None:
    shorter = _uniform(17.5, losses=LOSSLESS, radiates=False).scaled(0.8)

    assert shorter.length_cm == pytest.approx(14.0)
    assert _frequencies(shorter) == pytest.approx([625.0, 1875.0, 3125.0], rel=1e-4)


def test_two_tube_resonances_follow_the_area_ratio() -> None:
    # Closed back tube of area 1 and open front tube of area 3, each 8.75 cm:
    # tan(kl)^2 = 3, so kl = pi/3, 2pi/3, 4pi/3 and f = c / (6 l) times 1, 2, 4.
    lengths = tuple([8.75 / 20] * 40)
    areas = tuple([1.0] * 20 + [3.0] * 20)

    found = _frequencies(Tract(lengths, areas, LOSSLESS, radiates=False), limit_hz=3_000.0)

    assert found == pytest.approx([666.67, 1333.33, 2666.67], rel=1e-4)


def test_lip_radiation_lengthens_the_tube_by_the_end_correction() -> None:
    # Radius sqrt(3/pi) = 0.977 cm; end correction 8a/(3 pi) = 0.829 cm;
    # 35000 / (4 * 18.329) = 477.4 Hz.
    first = resonances(_uniform(17.5, losses=LOSSLESS), max_frequency_hz=1_000.0)[0]

    assert first.frequency_hz == pytest.approx(477.4, rel=0.005)
    assert first.bandwidth_hz > 1.0


def test_wall_and_viscous_losses_give_the_first_resonance_a_speech_like_bandwidth() -> None:
    first = resonances(_uniform(17.5), max_frequency_hz=1_000.0)[0]

    assert 40.0 < first.bandwidth_hz < 120.0


def test_a_glottal_opening_widens_the_first_resonance() -> None:
    closed = resonances(tract(SHAPES["i"], 15.5), max_frequency_hz=1_000.0)[0]
    leaky = resonances(tract(SHAPES["i"], 15.5, glottal_area_cm2=0.08), max_frequency_hz=1_000.0)[0]

    assert leaky.bandwidth_hz > 1.5 * closed.bandwidth_hz


def test_transfer_function_peaks_sit_on_the_reported_resonances() -> None:
    shape_tract = tract(SHAPES["a"], 14.0)
    grid = np.arange(100.0, 3_000.0, 1.0)
    magnitude = np.abs(transfer_function(shape_tract, grid))
    peaks = grid[1:-1][(magnitude[1:-1] > magnitude[:-2]) & (magnitude[1:-1] > magnitude[2:])]

    assert _frequencies(shape_tract, 3_000.0) == pytest.approx(list(peaks), abs=15.0)


@pytest.mark.parametrize(
    ("name", "f1_range", "f2_range"),
    [
        ("i", (250.0, 350.0), (1700.0, 2400.0)),
        ("a", (650.0, 850.0), (1100.0, 1500.0)),
        ("u", (250.0, 380.0), (700.0, 1000.0)),
        ("schwa", (450.0, 600.0), (1400.0, 1700.0)),
    ],
)
def test_named_shapes_resonate_in_their_vowel_regions(
    name: str, f1_range: tuple[float, float], f2_range: tuple[float, float]
) -> None:
    first, second = _frequencies(tract(SHAPES[name]))[:2]

    assert f1_range[0] < first < f1_range[1]
    assert f2_range[0] < second < f2_range[1]


def test_area_function_runs_from_the_larynx_tube_to_the_lip_area() -> None:
    areas = area_function(Shape(8.0, 2.0, 0.75, 0.3, 0.12, 1.6))

    assert areas[0] == pytest.approx(0.5, abs=0.01)
    assert areas[-1] == pytest.approx(1.6, abs=0.01)
    assert areas.min() == pytest.approx(0.3, abs=0.1)
    assert areas.max() == pytest.approx(8.0, abs=0.1)


def test_blend_moves_each_parameter_linearly() -> None:
    halfway = blend(SHAPES["i"], SHAPES["a"], 0.5)

    assert halfway.back_area == pytest.approx(4.55)
    assert halfway.constriction_position == pytest.approx(0.53)


def test_mismatched_sections_are_refused() -> None:
    with pytest.raises(ValueError, match="equal size"):
        Tract((1.0, 1.0), (3.0,))
