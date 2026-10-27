"""Tests for broad-pole detection and model-order selection."""

import numpy as np
import pytest

from tests.test_engine.formant_helpers import (
    _search_scored_table,
)
from vocal_analyzer.engine.formant_analysis import (
    CORRIDOR_CEILINGS_HZ,
    prepare_formant_analysis,
)

_LOW_F0_FRONT_TABLE = {
    4500: (0.003, (463.0, 1797.0, 2705.0)),
    4750: (0.004, (466.0, 1939.0, 2718.0)),
    5000: (0.006, (470.0, 2131.0, 2730.0)),
    5250: (0.011, (475.0, 2468.0, 2718.0)),
    5500: (0.011, (480.0, 2690.0, 2971.0)),
    5750: (0.006, (483.0, 2682.0, 3304.0)),
    6000: (0.006, (485.0, 2679.0, 3288.0)),
    6250: (0.008, (486.0, 2675.0, 3268.0)),
    6500: (0.007, (487.0, 2672.0, 3253.0)),
}


_LOW_F0_FRONT_BANDWIDTHS = {
    4500: (63.0, 945.0, 106.0),
    4750: (71.0, 984.0, 106.0),
    5000: (83.0, 1108.0, 131.0),
    5250: (107.0, 1453.0, 187.0),
    5500: (132.0, 184.0, 1947.0),
    5750: (150.0, 161.0, 278.0),
    6000: (159.0, 152.0, 278.0),
    6250: (161.0, 144.0, 270.0),
    6500: (162.0, 131.0, 235.0),
}


def test_uniformly_wide_bandwidths_leave_the_choice_to_roughness(
    monkeypatch: pytest.MonkeyPatch,
):
    """A recording whose F1-F3 are broad at every ceiling still gets its smoothest ceiling."""
    roughness = [9.0, 8.0, 7.0, 6.0, 2.0, 3.0, 5.0, 6.0, 7.0]
    table = {
        ceiling: (cost, (500.0, 1500.0, 2500.0))
        for ceiling, cost in zip(CORRIDOR_CEILINGS_HZ, roughness, strict=True)
    }
    wide = {ceiling: (900.0, 900.0, 900.0) for ceiling in CORRIDOR_CEILINGS_HZ}

    selection, _ = _search_scored_table(monkeypatch, table, wide)

    assert selection is not None
    assert selection.formant_ceiling_hz == 5500.0


@pytest.mark.parametrize("broad_slot", [1, 2], ids=["f2", "f3"])
def test_corridor_reduces_order_when_coarse_winner_has_a_broad_slot(
    monkeypatch: pytest.MonkeyPatch, broad_slot: int
):
    table = {ceiling: (0.0, (500.0, 1400.0, 2600.0)) for ceiling in CORRIDOR_CEILINGS_HZ}
    widths = [100.0, 100.0, 100.0]
    widths[broad_slot] = 1200.0
    bandwidths = {ceiling: tuple(widths) for ceiling in CORRIDOR_CEILINGS_HZ}
    table[6500] = (10.0, (500.0, 1400.0, 2600.0))
    bandwidths[6500] = (100.0, 100.0, 100.0)
    reduced = {
        ceiling: (abs(ceiling - 5250) / 1000 + 0.01, (500.0, 2600.0, 3300.0))
        for ceiling in CORRIDOR_CEILINGS_HZ
    }

    selection, sound = _search_scored_table(monkeypatch, table, bandwidths, reduced_table=reduced)

    assert selection is not None
    assert selection.formant_ceiling_hz == 5250.0
    assert selection.formant.max_number_of_formants == 4
    assert selection.bandwidth == 0.0
    assert selection.reduced_order_search_ran
    assert {order for order, _ in sound.requested_fits} == {4, 5}
    assert len(sound.requested_fits) == len(set(sound.requested_fits))


@pytest.mark.parametrize(
    "widths, narrow_coarse",
    [
        ((1200.0, 100.0, 100.0), False),
        ((100.0, 600.0, 600.0), False),
        ((100.0, 1200.0, 100.0), True),
    ],
    ids=["broad-f1-only", "at-limit", "one-narrow-coarse-fit"],
)
def test_corridor_keeps_original_order_when_coarse_winner_has_no_broad_f2_or_f3(
    monkeypatch: pytest.MonkeyPatch, widths: tuple[float, float, float], narrow_coarse: bool
):
    table = {ceiling: (0.0, (500.0, 1500.0, 2500.0)) for ceiling in CORRIDOR_CEILINGS_HZ}
    bandwidths = {ceiling: widths for ceiling in CORRIDOR_CEILINGS_HZ}
    if narrow_coarse:
        bandwidths[6500] = (100.0, 100.0, 100.0)

    selection, sound = _search_scored_table(monkeypatch, table, bandwidths)

    assert selection is not None
    assert selection.formant.max_number_of_formants == 5
    assert not selection.reduced_order_search_ran
    assert {order for order, _ in sound.requested_fits} == {5}


@pytest.mark.parametrize(
    "winner_widths, expected_order, expected_ceiling",
    [
        ((100.0, 900.0, 100.0), 4, 4500.0),
        ((100.0, 100.0, 100.0), 5, 5500.0),
    ],
    ids=["broad-fallback-winner", "narrow-fallback-winner"],
)
def test_corridor_uses_coarse_roughness_fallback_to_decide_retry(
    monkeypatch: pytest.MonkeyPatch,
    winner_widths: tuple[float, float, float],
    expected_order: int,
    expected_ceiling: float,
):
    table = {ceiling: (10.0, (500.0, 1500.0, 1600.0)) for ceiling in CORRIDOR_CEILINGS_HZ}
    table[5500] = (0.0, (500.0, 1500.0, 1600.0))
    bandwidths = {4500: (100.0, 1200.0, 100.0), 5500: winner_widths}
    reduced = {ceiling: (0.0, (500.0, 1500.0, 2500.0)) for ceiling in CORRIDOR_CEILINGS_HZ}

    selection, _ = _search_scored_table(monkeypatch, table, bandwidths, reduced_table=reduced)

    assert selection is not None
    assert selection.formant.max_number_of_formants == expected_order
    assert selection.formant_ceiling_hz == expected_ceiling
    assert selection.reduced_order_search_ran == (expected_order == 4)


@pytest.mark.parametrize("implausible", [False, True], ids=["higher-bandwidth", "implausible"])
def test_corridor_keeps_original_fit_when_reduced_order_ranks_worse(
    monkeypatch: pytest.MonkeyPatch, implausible: bool
):
    table = {ceiling: (0.0, (500.0, 1500.0, 2500.0)) for ceiling in CORRIDOR_CEILINGS_HZ}
    bandwidths = {ceiling: (100.0, 900.0, 100.0) for ceiling in CORRIDOR_CEILINGS_HZ}
    reduced = {
        ceiling: (0.0, (500.0, 1500.0, 1600.0) if implausible else (500.0, 1500.0, 2500.0))
        for ceiling in CORRIDOR_CEILINGS_HZ
    }
    reduced_bandwidths = {ceiling: (100.0, 1800.0, 100.0) for ceiling in CORRIDOR_CEILINGS_HZ}

    selection, sound = _search_scored_table(
        monkeypatch, table, bandwidths, reduced_table=reduced, reduced_bandwidths=reduced_bandwidths
    )

    assert selection is not None
    assert selection.formant.max_number_of_formants == 5
    assert selection.formant_ceiling_hz == 4500.0
    assert selection.reduced_order_search_ran

    prepared = prepare_formant_analysis(sound, voiced_times=np.linspace(0.1, 1.0, 10))

    assert prepared.ceiling_search_ran
    assert prepared.reduced_order_search_ran
    assert prepared.formant.max_number_of_formants == 5


def test_corridor_compares_model_orders_against_combined_coarse_consensus(
    monkeypatch: pytest.MonkeyPatch,
):
    table = {ceiling: (0.0, (400.0, 800.0, 4200.0)) for ceiling in CORRIDOR_CEILINGS_HZ}
    bandwidths = {ceiling: (100.0, 1200.0, 100.0) for ceiling in CORRIDOR_CEILINGS_HZ}
    reduced = {ceiling: (0.0, (400.0, 3200.0, 4200.0)) for ceiling in CORRIDOR_CEILINGS_HZ}

    selection, _ = _search_scored_table(monkeypatch, table, bandwidths, reduced_table=reduced)

    assert selection is not None
    assert selection.formant.max_number_of_formants == 4
    # Equal coarse groups give an F2 consensus of 1600 Hz; both groups are a
    # factor 2 away, or 1.6 after the 1.25 identity tolerance.
    assert selection.identity == pytest.approx(12 * np.log(1.6) ** 2)


def test_corridor_retains_original_refinement_when_combined_consensus_moves(
    monkeypatch: pytest.MonkeyPatch,
):
    table = {ceiling: (10.0, (400.0, 800.0, 3000.0)) for ceiling in CORRIDOR_CEILINGS_HZ}
    table[5000] = (0.0, (400.0, 800.0, 3000.0))
    table[6000] = (0.1, (400.0, 1600.0, 3000.0))
    table[6500] = (10.0, (400.0, 1600.0, 3000.0))
    table[5250] = (0.0, (400.0, 1600.0, 3000.0))
    bandwidths = {ceiling: (100.0, 1200.0, 100.0) for ceiling in CORRIDOR_CEILINGS_HZ}
    reduced = {ceiling: (10.0, (400.0, 1600.0, 3000.0)) for ceiling in CORRIDOR_CEILINGS_HZ}

    selection, _ = _search_scored_table(monkeypatch, table, bandwidths, reduced_table=reduced)

    assert selection is not None
    assert selection.formant.max_number_of_formants == 5
    assert selection.formant_ceiling_hz == 5250.0
    assert selection.identity == 0.0


def test_corridor_rejects_a_smoother_track_with_a_surplus_pole(monkeypatch: pytest.MonkeyPatch):
    """#749: a ceiling too low for five resonances loses despite smoother tracks.

    4500 Hz is the smoothest plausible ceiling, but its F2 slot holds a 945 Hz
    wide surplus pole and F2 reads 1797 Hz against a 2713 Hz target. 5750 and
    6000 Hz tie on roughness with narrow bandwidths, and the tie goes to the
    lower ceiling.
    """
    selection, _ = _search_scored_table(monkeypatch, _LOW_F0_FRONT_TABLE, _LOW_F0_FRONT_BANDWIDTHS)

    assert selection is not None
    assert selection.formant_ceiling_hz == 5750.0
    assert selection.bandwidth == 0.0
