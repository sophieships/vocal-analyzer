"""Tests for broad-pole detection and model-order selection."""

import math

import numpy as np
import pytest

from tests.test_engine.formant_helpers import (
    _CeilingFormant,
    _search_scored_table,
)
from vocal_analyzer.engine.formant_analysis import (
    CORRIDOR_CEILINGS_HZ,
    PreparedFormantAnalysis,
    prepare_formant_analysis,
)
from vocal_analyzer.engine.formants import collect_whole_recording_formants
from vocal_analyzer.engine.pitch import VoicedFrameInfo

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


_VOICED_TIMES = np.linspace(0.1, 1.0, 10)
_WINNER_MEDIANS = (500.0, 1500.0, 2500.0)


def _per_frame(setting, time):
    """A constant, or the entry for the voiced frame at *time* in a ten-entry list."""
    if isinstance(setting, list):
        return setting[int(np.argmin(np.abs(_VOICED_TIMES - time)))]
    return setting


def _search_f4(
    monkeypatch,
    *,
    f4=3000.0,
    f4_width=1000.0,
    f5_width=200.0,
    refit_f4=4250.0,
    refit_width=300.0,
    refit_medians=_WINNER_MEDIANS,
    coarse_retry=False,
    pattern_order=5,
    max_number_of_formants=5,
    winner_reduced_order=False,
):
    """Search a table whose 5250 Hz winner of order *pattern_order* shows the broad-F4 pattern.

    That winner has F3 at 2500 Hz, F4 *f4* with bandwidth *f4_width* and F5 at 4300 Hz with
    bandwidth *f5_width*. Its refit, one order lower at the same ceiling, has F4 *refit_f4*
    with bandwidth *refit_width* and F1-F3 medians *refit_medians*. A setting given as a
    list holds one value per voiced frame. Every other fit has a 100 Hz F4 at 3500 Hz.
    """

    def width(fit, index, time):
        if fit.ceiling == 5250 and fit.max_number_of_formants == pattern_order:
            return _per_frame({4: f4_width, 5: f5_width}.get(index, 100.0), time)
        if fit.ceiling == 5250 and fit.max_number_of_formants == pattern_order - 1:
            return _per_frame(refit_width, time) if index == 4 else 100.0
        return 100.0

    def value(fit, index, time):
        if fit.ceiling == 5250 and fit.max_number_of_formants == pattern_order:
            return _per_frame({4: f4, 5: 4300.0}.get(index, float("nan")), time)
        if fit.ceiling == 5250 and fit.max_number_of_formants == pattern_order - 1:
            return _per_frame(refit_f4, time) if index == 4 else float("nan")
        return 3500.0 if index == 4 else float("nan")

    monkeypatch.setattr(_CeilingFormant, "get_bandwidth_at_time", width)
    monkeypatch.setattr(_CeilingFormant, "get_value_at_time", value)
    table = {c: (abs(c - 5250) / 1000, _WINNER_MEDIANS) for c in CORRIDOR_CEILINGS_HZ}
    # The coarse winner's broad F2 makes the search also fit one order lower at every
    # coarse ceiling. With *winner_reduced_order* those fits cost less and win.
    reduced_rise = -1.0 if winner_reduced_order else 10.0
    reduced = {c: (cost + reduced_rise, _WINNER_MEDIANS) for c, (cost, _) in table.items()}
    reduced[5250] = (reduced[5250][0], refit_medians)
    widths = {c: (100.0, 601.0, 100.0) for c in table} if coarse_retry else None
    return _search_scored_table(
        monkeypatch,
        table,
        widths,
        reduced_table=reduced,
        max_number_of_formants=max_number_of_formants,
    )


def _saved_medians(selection):
    """The whole-recording F1-F4 medians saved from *selection* over the ten voiced frames."""
    analysis = PreparedFormantAnalysis(
        formant=selection.formant,
        formant_ceiling_hz=selection.formant_ceiling_hz,
        f4_formant=selection.f4_formant,
    )
    voiced = VoicedFrameInfo(_VOICED_TIMES, np.ones(len(_VOICED_TIMES), dtype=bool), 10)
    return collect_whole_recording_formants(voiced, analysis=analysis).medians


@pytest.mark.parametrize(
    ("coarse_retry", "overrides", "saved_f4"),
    [
        (False, {}, 4250.0),
        (True, {}, 4250.0),
        (False, {"refit_f4": 5250.0}, 5250.0),
        (False, {"refit_medians": (625.0, 1500.0, 2500.0)}, 4250.0),
        (
            False,
            {"refit_width": [300.0] * 4 + [5000.0] * 6, "refit_f4": [4250.0] * 4 + [5300.0] * 6},
            4250.0,
        ),
        (False, {"refit_width": [300.0] * 9 + [float("nan")]}, 4250.0),
        (False, {"refit_f4": 2501.0}, 2501.0),
    ],
    ids=[
        "new-fit",
        "cached-fit",
        "f4-at-ceiling",
        "identity-at-limit",
        "f4-above-ceiling-ignored",
        "refit-width-partly-undefined",
        "f4-just-above-f3",
    ],
)
def test_adopted_refit_supplies_only_f4(monkeypatch, coarse_retry, overrides, saved_f4):
    # 625 / 500 = 1.25, the inclusive identity limit. In the f4-above-ceiling-ignored case
    # the refit's F4 is usable and 300 Hz wide on four frames; the six frames above the
    # ceiling are 5000 Hz wide. The fits supply no F1-F3 readings, so none is saved.
    selection, sound = _search_f4(monkeypatch, coarse_retry=coarse_retry, **overrides)

    assert (selection.formant.max_number_of_formants, selection.formant.ceiling) == (5, 5250.0)
    assert selection.f4_formant.max_number_of_formants == 4
    assert selection.f4_formant.ceiling == 5250.0
    assert _saved_medians(selection) == {"f1": None, "f2": None, "f3": None, "f4": saved_f4}
    assert selection.reduced_order_search_ran is coarse_retry
    assert [c for order, c in sound.requested_fits if order == 4].count(5250.0) == 1


@pytest.mark.parametrize(
    ("overrides", "retried"),
    [
        ({"f4_width": 901.0}, True),
        ({"f4_width": 900.0}, False),
        ({"f4_width": float("nan")}, False),
        ({"f5_width": 600.0}, True),
        ({"f5_width": 601.0}, False),
        ({"f5_width": float("nan")}, False),
        # Median 500 Hz triggers; the mean, 620 Hz, would not.
        ({"f5_width": [500.0] * 8 + [1100.0] * 2}, True),
        # The undefined widths are left out: the median of 500, 600 and 700 Hz is 600 Hz.
        ({"f5_width": [500.0, 600.0, 700.0] + [float("nan")] * 7}, True),
        ({"f4": 3350.0}, True),
        ({"f4": 3351.0}, False),
        ({"f4": 3351.0, "f4_width": 1100.0}, True),
        ({"f4": 3351.0, "f4_width": 1099.0}, False),
        # Usable F4 at 3000 Hz on four frames; six frames at 6000 Hz are above the ceiling.
        ({"f4": [3000.0] * 4 + [6000.0] * 6}, True),
        # Usable F4 is 300 Hz wide; the five frames above the ceiling are 2500 Hz wide.
        ({"f4": [3000.0] * 5 + [6000.0] * 5, "f4_width": [300.0] * 5 + [2500.0] * 5}, False),
    ],
    ids=[
        "f4-above-limit",
        "f4-at-limit",
        "f4-undefined",
        "f5-at-limit",
        "f5-broad",
        "f5-undefined",
        "f5-median-of-mixed-widths",
        "f5-partly-undefined",
        "gap-at-limit",
        "gap-above-limit",
        "wide-f4-at-limit",
        "wide-f4-below-limit",
        "gap-from-usable-f4",
        "width-from-usable-f4",
    ],
)
def test_f4_refit_runs_only_on_the_broad_f4_pattern(monkeypatch, overrides, retried):
    # The winner's F3 median is 2500 Hz, so F4 at 3350 Hz is 850 Hz above it.
    selection, sound = _search_f4(monkeypatch, **overrides)

    assert ((4, 5250.0) in sound.requested_fits) is retried
    assert (selection.f4_formant is not None) is retried


@pytest.mark.parametrize("coarse_retry", [False, True], ids=["plain", "reduced-order"])
@pytest.mark.parametrize(
    "overrides",
    [
        {"refit_f4": float("nan")},
        {"refit_f4": 5251.0},
        {"refit_width": 1000.0},
        {"refit_medians": (500.0, 1500.0, 3126.0)},
        # Within the identity limit of the winner, but F3 - F2 = 290 Hz is implausible.
        {"refit_medians": (500.0, 1800.0, 2090.0)},
        # The winner's F3 median is 2500 Hz and stays the saved F3.
        {"refit_f4": 2500.0},
        {"refit_f4": 2400.0},
    ],
    ids=[
        "missing-f4",
        "above-ceiling",
        "equal-width",
        "identity",
        "implausible",
        "f4-at-f3",
        "f4-below-f3",
    ],
)
def test_rejected_refit_leaves_the_ordinary_result(monkeypatch, overrides, coarse_retry):
    # With *coarse_retry* the reduced-order search ran before the refit; a rejected refit
    # keeps that flag.
    selection, sound = _search_f4(monkeypatch, coarse_retry=coarse_retry, **overrides)

    assert (4, 5250.0) in sound.requested_fits
    assert (selection.formant.max_number_of_formants, selection.formant.ceiling) == (5, 5250.0)
    assert selection.f4_formant is None
    assert _saved_medians(selection) == {"f1": None, "f2": None, "f3": None, "f4": 3000.0}
    assert selection.reduced_order_search_ran is coarse_retry


def test_f4_refit_follows_a_five_formant_winner_of_a_six_formant_search(monkeypatch):
    selection, _ = _search_f4(
        monkeypatch, coarse_retry=True, max_number_of_formants=6, winner_reduced_order=True
    )

    assert selection.formant.max_number_of_formants == 5
    assert selection.f4_formant.max_number_of_formants == 4


def test_f4_refit_skips_a_six_formant_winner(monkeypatch):
    selection, sound = _search_f4(monkeypatch, pattern_order=6, max_number_of_formants=6)

    assert selection.formant.max_number_of_formants == 6
    assert selection.f4_formant is None
    assert [order for order, _ in sound.requested_fits if order < 6] == []


def _broad_f4_everywhere(monkeypatch):
    monkeypatch.setattr(
        _CeilingFormant,
        "get_bandwidth_at_time",
        lambda fit, index, time: {4: 1000.0, 5: 200.0}.get(index, 100.0),
    )
    monkeypatch.setattr(
        _CeilingFormant,
        "get_value_at_time",
        lambda fit, index, time: {4: 3000.0, 5: 4300.0}.get(index, float("nan")),
    )


def test_f4_refit_skips_a_four_formant_winner(monkeypatch):
    _broad_f4_everywhere(monkeypatch)
    table = {c: (1.0, _WINNER_MEDIANS) for c in CORRIDOR_CEILINGS_HZ}
    broad_f2 = {c: (100.0, 1000.0, 100.0) for c in table}
    reduced = {c: (0.0, _WINNER_MEDIANS) for c in table}

    selection, sound = _search_scored_table(monkeypatch, table, broad_f2, reduced_table=reduced)

    assert selection.formant.max_number_of_formants == 4
    assert selection.f4_formant is None
    assert [order for order, _ in sound.requested_fits if order < 4] == []


def test_f4_refit_skips_an_implausible_winner(monkeypatch):
    _broad_f4_everywhere(monkeypatch)
    # F1 below 150 Hz fails the plausibility floor at every ceiling.
    table = {c: (abs(c - 5250) / 1000, (100.0, 1500.0, 2500.0)) for c in CORRIDOR_CEILINGS_HZ}

    selection, sound = _search_scored_table(monkeypatch, table)

    assert selection.formant.max_number_of_formants == 5
    assert [order for order, _ in sound.requested_fits if order == 4] == []


# Values and bandwidths by model order and formant index.
_STEADY_VALUES = {
    5: {1: 500.0, 2: 1500.0, 3: 2600.0, 4: 3000.0, 5: 3900.0},
    4: {1: 520.0, 2: 1560.0, 3: 2700.0, 4: 3900.0},
}
_STEADY_WIDTHS = {5: {4: 1000.0, 5: 150.0}, 4: {4: 150.0}}


class _SteadyFit:
    """A steady vowel's Burg fit: five formants put a broad pole between F3 and F4."""

    def __init__(self, order):
        self.order = order

    def get_value_at_time(self, index, time):
        return _STEADY_VALUES[self.order].get(index, math.nan)

    def get_bandwidth_at_time(self, index, time):
        return _STEADY_WIDTHS[self.order].get(index, 100.0)


class _SteadySound:
    def fit(self, *, max_number_of_formants, maximum_formant):
        return _SteadyFit(max_number_of_formants)


def test_saved_medians_take_f4_from_the_refit_and_f1_to_f3_from_the_winner():
    times = np.linspace(0.1, 0.9, 9)

    prepared = prepare_formant_analysis(_SteadySound(), voiced_times=times)
    summary = collect_whole_recording_formants(
        VoicedFrameInfo(times, np.ones(len(times), dtype=bool), len(times)), analysis=prepared
    )

    assert prepared.f4_refit_adopted
    assert summary.medians == {"f1": 500.0, "f2": 1500.0, "f3": 2600.0, "f4": 3900.0}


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


@pytest.mark.parametrize("broad_slot", [0, 1, 2], ids=["f1", "f2", "f3"])
def test_corridor_reduces_order_when_coarse_winner_has_a_broad_slot(
    monkeypatch: pytest.MonkeyPatch, broad_slot: int
):
    table = {ceiling: (0.0, (500.0, 1400.0, 2600.0)) for ceiling in CORRIDOR_CEILINGS_HZ}
    widths = [100.0, 100.0, 100.0]
    widths[broad_slot] = 1200.0
    bandwidths = {ceiling: tuple(widths) for ceiling in CORRIDOR_CEILINGS_HZ}
    table[5000] = (10.0, (500.0, 1400.0, 2600.0))
    bandwidths[5000] = (100.0, 100.0, 100.0)
    table[6500] = (0.0, (500.0, 1400.0, 1500.0))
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
        ((600.0, 600.0, 600.0), False),
        ((100.0, 1200.0, 100.0), True),
    ],
    ids=["at-limit", "narrow-coarse-winner"],
)
def test_corridor_keeps_original_order_when_coarse_winner_has_no_broad_slot(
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


def test_corridor_ranks_reduced_order_against_its_own_coarse_consensus(
    monkeypatch: pytest.MonkeyPatch,
):
    table = {ceiling: (0.0, (400.0, 800.0, 4200.0)) for ceiling in CORRIDOR_CEILINGS_HZ}
    bandwidths = {ceiling: (100.0, 1200.0, 100.0) for ceiling in CORRIDOR_CEILINGS_HZ}
    reduced = {ceiling: (1.0, (400.0, 3200.0, 4200.0)) for ceiling in CORRIDOR_CEILINGS_HZ}
    reduced[4500] = (0.0, (400.0, 800.0, 4200.0))
    reduced[5250] = (0.5, (400.0, 3200.0, 4200.0))

    selection, _ = _search_scored_table(monkeypatch, table, bandwidths, reduced_table=reduced)

    assert selection is not None
    assert selection.formant.max_number_of_formants == 4
    assert selection.formant_ceiling_hz == 5250.0
    assert selection.identity == 0.0


def test_corridor_ranks_original_order_against_its_own_coarse_consensus(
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
    assert selection.formant_ceiling_hz == 5000.0
    assert selection.identity == 0.0


def test_corridor_rejects_a_smoother_track_with_a_surplus_pole(monkeypatch: pytest.MonkeyPatch):
    """A ceiling too low for five resonances loses despite smoother tracks.

    4500 Hz is the smoothest plausible ceiling, but its F2 slot holds a 945 Hz
    wide surplus pole and F2 reads 1797 Hz against a 2713 Hz target. 5750 and
    6000 Hz tie on roughness with narrow bandwidths, and the tie goes to the
    lower ceiling.
    """
    selection, _ = _search_scored_table(monkeypatch, _LOW_F0_FRONT_TABLE, _LOW_F0_FRONT_BANDWIDTHS)

    assert selection is not None
    assert selection.formant_ceiling_hz == 5750.0
    assert selection.bandwidth == 0.0


pytestmark = pytest.mark.usefixtures("fake_burg")
