"""Tests for broad-pole detection and model-order selection."""

import math
from dataclasses import replace

import numpy as np
import pytest

from tests.test_engine.formant_helpers import (
    _CeilingFormant,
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


_VOICED_TIMES = np.linspace(0.1, 1.0, 10)


def _search_f4(
    monkeypatch, *, winner_width=1000.0, winner_f5_width=200.0, refit_width=300.0,
    refit_f4=4250.0, refit_f4_frames=10, refit_medians=(625.0, 1500.0, 2500.0),
    refit_rise=10.0, coarse_retry=False,
):
    """Search a table whose 5250 Hz five-formant winner has a broad F4 and a narrow F5.

    The four-formant fits cost *refit_rise* more than the five-formant fit at the same
    ceiling, and their F4 is defined on the first *refit_f4_frames* voiced frames.
    """
    cutoff = _VOICED_TIMES[refit_f4_frames] if refit_f4_frames < len(_VOICED_TIMES) else 2.0

    def width(fit, index, time):
        if index not in (4, 5) or fit.ceiling != 5250:
            return 100.0
        if fit.max_number_of_formants == 5:
            return winner_width if index == 4 else winner_f5_width
        return refit_width if index == 4 else float("nan")

    def value(fit, index, time):
        if fit.max_number_of_formants == 5:
            return {4: 3500.0, 5: 4300.0}.get(index, float("nan"))
        return refit_f4 if index == 4 and time < cutoff else float("nan")

    monkeypatch.setattr(_CeilingFormant, "get_bandwidth_at_time", width)
    monkeypatch.setattr(_CeilingFormant, "get_value_at_time", value)
    table = {c: (abs(c - 5250) / 1000, (500.0, 1500.0, 2500.0)) for c in CORRIDOR_CEILINGS_HZ}
    reduced = {c: (cost + refit_rise, refit_medians) for c, (cost, _) in table.items()}
    widths = {c: (100.0, 601.0, 100.0) for c in table} if coarse_retry else None
    return _search_scored_table(monkeypatch, table, widths, reduced_table=reduced)


@pytest.mark.parametrize(
    ("cached", "overrides"),
    [
        (False, {}),
        (True, {}),
        (False, {"refit_f4": 5250.0}),
        (False, {"refit_f4_frames": 5}),
        (False, {"refit_rise": 12.0}),
    ],
    ids=["new-fit", "cached-fit", "f4-at-ceiling", "half-support", "cost-rise-at-limit"],
)
def test_broad_f4_with_narrow_f5_adopts_four_formants_at_the_winner(
    monkeypatch, cached, overrides
):
    # 625 / 500 = 1.25, the inclusive identity limit. 300 Hz is narrower than 1000 Hz.
    selection, sound = _search_f4(monkeypatch, coarse_retry=cached, **overrides)

    assert selection.formant_ceiling_hz == 5250.0
    assert selection.formant.max_number_of_formants == 4
    assert selection.f4_refit_adopted
    assert selection.reduced_order_search_ran
    reduced_ceilings = [c for order, c in sound.requested_fits if order == 4]
    assert reduced_ceilings.count(5250.0) == 1
    if not cached:
        assert reduced_ceilings == [5250.0]


@pytest.mark.parametrize(
    "overrides",
    [
        {"winner_width": 900.0},
        {"winner_width": float("nan")},
        {"winner_f5_width": 601.0},
        {"winner_f5_width": float("nan")},
    ],
    ids=["f4-at-limit", "f4-undefined", "broad-f5", "f5-undefined"],
)
def test_f4_retry_requires_broad_f4_and_narrow_f5(monkeypatch, overrides):
    selection, sound = _search_f4(monkeypatch, **overrides)

    assert selection.formant.max_number_of_formants == 5
    assert not selection.f4_refit_adopted
    assert [order for order, _ in sound.requested_fits if order == 4] == []


@pytest.mark.parametrize(
    "overrides",
    [
        {"refit_f4": float("nan")},
        {"refit_f4": 5251.0},
        {"refit_width": 1000.0},
        {"refit_width": float("nan")},
        {"refit_medians": (500.0, 1875.0, 2000.0)},
        {"refit_medians": (399.0, 1500.0, 2500.0)},
        {"refit_f4_frames": 4},
        {"refit_rise": 12.5},
    ],
    ids=[
        "missing-f4", "above-ceiling", "equal-width", "missing-width", "spacing", "identity",
        "sparse-f4", "cost-rise",
    ],
)
def test_rejected_f4_retry_returns_the_ordinary_search_result(monkeypatch, overrides):
    selection, sound = _search_f4(monkeypatch, **overrides)
    ordinary, _ = _search_f4(monkeypatch, winner_f5_width=601.0)

    assert (4, 5250.0) in sound.requested_fits
    assert selection.formant.max_number_of_formants == 5
    assert replace(selection, formant=None) == replace(ordinary, formant=None)
    assert not selection.f4_refit_adopted
    assert not selection.reduced_order_search_ran


def _broad_f4_everywhere(monkeypatch):
    monkeypatch.setattr(
        _CeilingFormant,
        "get_bandwidth_at_time",
        lambda fit, index, time: {4: 1000.0, 5: 200.0}.get(index, 100.0),
    )
    monkeypatch.setattr(
        _CeilingFormant,
        "get_value_at_time",
        lambda fit, index, time: {4: 3500.0, 5: 4300.0}.get(index, float("nan")),
    )


def test_f4_retry_skips_a_four_formant_winner(monkeypatch):
    _broad_f4_everywhere(monkeypatch)
    table = {c: (1.0, (500.0, 1500.0, 2500.0)) for c in CORRIDOR_CEILINGS_HZ}
    broad_f2 = {c: (100.0, 1000.0, 100.0) for c in table}
    reduced = {c: (0.0, (500.0, 1500.0, 2500.0)) for c in table}

    selection, sound = _search_scored_table(monkeypatch, table, broad_f2, reduced_table=reduced)

    assert selection.formant.max_number_of_formants == 4
    assert not selection.f4_refit_adopted
    assert [order for order, _ in sound.requested_fits if order < 4] == []


def test_f4_retry_skips_an_implausible_winner(monkeypatch):
    _broad_f4_everywhere(monkeypatch)
    # F1 below 150 Hz fails the plausibility floor at every ceiling.
    table = {c: (abs(c - 5250) / 1000, (100.0, 1500.0, 2500.0)) for c in CORRIDOR_CEILINGS_HZ}

    selection, sound = _search_scored_table(monkeypatch, table)

    assert selection.formant.max_number_of_formants == 5
    assert [order for order, _ in sound.requested_fits if order == 4] == []


class _TrackFit:
    """Burg fit whose four-formant version can have a rough, broad F3 and a sparse F4."""

    def __init__(self, order, *, rough_f3, sparse_f4):
        self.order, self.rough_f3, self.sparse_f4 = order, rough_f3, sparse_f4

    def get_value_at_time(self, index, time):
        if self.order == 5:
            return {1: 500.0, 2: 1500.0, 3: 2600.0, 4: 3400.0, 5: 3900.0}[index]
        if index == 3:
            return 4200.0 if self.rough_f3 and time in (1, 3, 5, 7) else 2600.0
        if index == 4:
            return 3900.0 if time == 0 or not self.sparse_f4 else math.nan
        return {1: 500.0, 2: 1500.0}.get(index, math.nan)

    def get_bandwidth_at_time(self, index, time):
        if self.order == 5:
            return {4: 1000.0, 5: 150.0}.get(index, 100.0)
        if index == 3:
            return 1500.0 if self.rough_f3 else 100.0
        return {1: 100.0, 2: 100.0, 4: 150.0}.get(index, math.nan)


class _TrackSound:
    def __init__(self, **fit):
        self.fit = fit

    def to_formant_burg(self, *, max_number_of_formants, maximum_formant):
        return _TrackFit(max_number_of_formants, **self.fit)


@pytest.mark.parametrize(
    ("rough_f3", "sparse_f4", "adopted"),
    [(True, True, False), (True, False, False), (False, True, False), (False, False, True)],
    ids=["rough-and-sparse", "rough", "sparse", "clean"],
)
def test_f4_refit_must_keep_smooth_tracks_and_f4_support(rough_f3, sparse_f4, adopted):
    # F1-F3 medians stay at 500/1500/2600 Hz, so the identity check passes in every case.
    # The rough refit raises F3 roughness by 3.03 and its F3 bandwidth cost by 10.07; the
    # sparse refit keeps F4 on 1 of 9 frames where the five-formant fit had 9.
    times = np.arange(9, dtype=float)
    sound = _TrackSound(rough_f3=rough_f3, sparse_f4=sparse_f4)

    prepared = prepare_formant_analysis(sound, voiced_times=times)

    assert prepared.formant.order == (4 if adopted else 5)
    assert prepared.f4_refit_adopted is adopted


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
