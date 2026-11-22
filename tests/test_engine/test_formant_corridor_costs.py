"""Tests for physical plausibility and formant identity costs."""

import logging

import numpy as np
import pytest

from tests.test_engine.formant_helpers import (
    _COARSE_CANDIDATE_COUNT,
    _NarrowBandFormant,
    _search_scored_table,
)
from vocal_analyzer.engine.formant_analysis import (
    CORRIDOR_CEILINGS_HZ,
    _select_formant_analysis_corridor,
)

_SPAA_MALE_U_TABLE = {
    4500: (10.94, (399.0, 867.0, 2606.0)),
    4750: (10.40, (388.0, 830.0, 2606.0)),
    5000: (9.95, (377.0, 794.0, 2607.0)),
    5250: (8.38, (376.0, 800.0, 2604.0)),
    5500: (9.00, (380.0, 790.0, 2610.0)),
    5750: (390.36, (411.0, 737.0, 2640.0)),
    6000: (20.00, (420.0, 760.0, 2650.0)),
    6250: (7.73, (481.0, 2650.0, 2870.0)),
    6500: (2.91, (484.0, 2640.0, 2868.0)),
}


def test_identity_cost_outweighs_roughness_for_a_plausible_lost_f2_track(
    monkeypatch: pytest.MonkeyPatch,
):
    """A lost-F2 track that passes the floor still loses to the consensus.

    6500 Hz reports F2 2300 Hz with F3 3100 Hz: ordered and spaced like a real
    vowel, so the floor keeps it, but its F2 disagrees with every other ceiling.
    Its roughness advantage (2.91 against 8.38) is the one from #476.
    """
    table = dict(_SPAA_MALE_U_TABLE)
    table[6250] = (7.73, (481.0, 2300.0, 3100.0))
    table[6500] = (2.91, (484.0, 2300.0, 3100.0))

    selection, _ = _search_scored_table(monkeypatch, table)

    assert selection is not None
    assert selection.formant_ceiling_hz == 5250.0
    assert selection.plausible == selection.evaluated


@pytest.mark.parametrize(
    "medians",
    [
        pytest.param((500.0, 14050.9, 15000.0), id="above-ceiling-421"),
        pytest.param((500.0, 1500.0, float("nan")), id="no-finite-f3"),
        pytest.param((1500.0, 900.0, 2500.0), id="f1-above-f2"),
        pytest.param((500.0, 600.0, 2500.0), id="f2-f1-too-close"),
        pytest.param((484.0, 2640.0, 2868.0), id="f3-f2-too-close-476"),
        pytest.param((100.0, 1500.0, 2500.0), id="f1-below-band"),
    ],
)
def test_implausible_candidate_never_wins(
    monkeypatch: pytest.MonkeyPatch,
    medians: tuple[float, float, float],
):
    """The smoothest candidate loses when its medians are impossible."""
    table = {ceiling: (5.0, (500.0, 1500.0, 2500.0)) for ceiling in CORRIDOR_CEILINGS_HZ}
    table[5500] = (0.0, medians)

    selection, _ = _search_scored_table(monkeypatch, table)

    assert selection is not None
    assert selection.formant_ceiling_hz != 5500.0


@pytest.mark.parametrize(
    "medians",
    [
        pytest.param((450.0, 3700.0, 4700.0), id="child-i"),
        pytest.param((1100.0, 1500.0, 3100.0), id="soprano-a"),
        pytest.param((900.0, 4300.0, 5300.0), id="high-child-front"),
    ],
)
def test_high_voice_tracks_stay_plausible(
    monkeypatch: pytest.MonkeyPatch,
    medians: tuple[float, float, float],
):
    """Children's and sopranos' formants are atypical for adults but possible."""
    table = {ceiling: (5.0, medians) for ceiling in CORRIDOR_CEILINGS_HZ}
    table[6500] = (1.0, medians)

    selection, _ = _search_scored_table(monkeypatch, table)

    assert selection is not None
    assert selection.formant_ceiling_hz == 6500.0
    assert selection.plausible > 0


def test_corridor_prefers_honest_nan_sibling_over_421_out_of_band_track():
    """A whole track above the ceiling (#421) loses to a sibling with a NaN frame."""

    class _Sound:
        def to_formant_burg(self, **kwargs):
            ceiling = kwargs["maximum_formant"]

            class _Formant(_NarrowBandFormant):
                def __init__(self) -> None:
                    self._time_index: dict[float, int] = {}

                def get_value_at_time(self, formant_index: int, time: float) -> float:
                    frame = self._time_index.setdefault(time, len(self._time_index) % 4)
                    if ceiling == 5500.0:
                        return {1: 500.0, 2: 14050.9, 3: 15000.0}.get(formant_index, float("nan"))
                    if formant_index == 2 and frame == 1:
                        return float("nan")
                    return {1: 500.0, 2: 1500.0, 3: 2500.0}.get(formant_index, float("nan"))

            return _Formant()

    selection = _select_formant_analysis_corridor(
        _Sound(),
        np.linspace(0.1, 0.4, 4),
        max_number_of_formants=5,
    )

    assert selection is not None
    assert selection.formant_ceiling_hz != 5500.0
    assert selection.score > 0.0


def test_all_implausible_candidates_fall_back_to_roughness(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    """The floor alone never fails the search; it warns and ranks by roughness."""
    roughness = [9.0, 8.0, 7.0, 6.0, 2.0, 3.0, 5.0, 6.0, 7.0]
    table = {
        ceiling: (cost, (484.0, 2640.0, 2868.0))
        for ceiling, cost in zip(CORRIDOR_CEILINGS_HZ, roughness, strict=True)
    }

    with caplog.at_level(logging.WARNING):
        selection, _ = _search_scored_table(monkeypatch, table)

    assert selection is not None
    assert selection.formant_ceiling_hz == 5500.0
    assert selection.plausible == 0
    assert "no plausible candidate" in caplog.text


def test_consensus_ignores_implausible_coarse_candidates(monkeypatch: pytest.MonkeyPatch):
    """Implausible coarse candidates cannot move the consensus.

    The plausible coarse F2 medians are 700, 1000 and 1400 Hz (consensus
    1000 Hz). Two implausible coarse candidates at F2 3000 Hz would move a
    consensus over every coarse candidate to 1400 Hz. With equal roughness the
    winner is the candidate that matches the consensus.
    """
    table = {ceiling: (50.0, (500.0, 1000.0, 2500.0)) for ceiling in CORRIDOR_CEILINGS_HZ}
    table[4500] = (0.5, (500.0, 700.0, 2500.0))
    table[5000] = (0.5, (500.0, 1000.0, 2500.0))
    table[5500] = (0.5, (500.0, 1400.0, 2500.0))
    table[6000] = (0.5, (500.0, 3000.0, 3100.0))
    table[6500] = (0.5, (500.0, 3000.0, 3100.0))

    selection, _ = _search_scored_table(monkeypatch, table)

    assert selection is not None
    assert selection.formant_ceiling_hz == 5000.0
    assert selection.identity == pytest.approx(0.0, abs=1e-12)


def test_even_split_consensus_favours_neither_group(monkeypatch: pytest.MonkeyPatch):
    """Two plausible coarse candidates that disagree pay the same identity cost.

    5000 Hz is an honest back vowel (F2 800 Hz); 6500 Hz a lost-F2 track that
    still passes the floor (F2 2300 Hz, F3 3100 Hz). Every other ceiling is
    implausible. With equal roughness the identity term must not break the tie
    toward either side, so the lower ceiling wins.
    """
    impossible = (500.0, 3000.0, 2500.0)
    table = {ceiling: (1.0, impossible) for ceiling in CORRIDOR_CEILINGS_HZ}
    table[5000] = (1.0, (380.0, 800.0, 2600.0))
    table[6500] = (1.0, (480.0, 2300.0, 3100.0))

    selection, _ = _search_scored_table(monkeypatch, table)

    assert selection is not None
    assert selection.formant_ceiling_hz == 5000.0
    assert selection.plausible == 2


def test_steady_vowel_keeps_the_smoothest_ceiling(monkeypatch: pytest.MonkeyPatch):
    """Ceiling-dependent formant shifts do not outvote roughness.

    A steady synthetic /a/ is nearly equally smooth at every ceiling, and its
    F1 estimate rises from 800 Hz to 1000 Hz as the ceiling rises (the #487
    KlattGrid anchors). The formants keep their identity, so the smoothest
    ceiling at the low end of the grid still wins instead of the grid middle.
    """
    f1 = [800.0, 800.0, 830.0, 880.0, 930.0, 960.0, 980.0, 1000.0, 1000.0]
    f3 = [2290.0, 2290.0, 2320.0, 2380.0, 2420.0, 2440.0, 2450.0, 2460.0, 2460.0]
    table = {
        ceiling: (0.0024, (low, 1200.0, high))
        for ceiling, low, high in zip(CORRIDOR_CEILINGS_HZ, f1, f3, strict=True)
    }
    table[4750] = (0.0001, (800.0, 1197.0, 2290.0))

    selection, _ = _search_scored_table(monkeypatch, table)

    assert selection is not None
    assert selection.formant_ceiling_hz == 4750.0


def test_floor_and_identity_keep_the_burg_evaluation_budget(monkeypatch: pytest.MonkeyPatch):
    """The coarse pass plus at most two refine neighbors, each at most once."""
    selection, sound = _search_scored_table(monkeypatch, _SPAA_MALE_U_TABLE)

    assert selection is not None
    assert len(sound.requested_ceilings) == len(set(sound.requested_ceilings))
    assert len(sound.requested_ceilings) <= _COARSE_CANDIDATE_COUNT + 2
    assert selection.evaluated == len(sound.requested_ceilings)


def test_corridor_rejects_the_476_lost_f2_winner(monkeypatch: pytest.MonkeyPatch):
    """The #476 table's smoothest ceilings lost F2; the search must not pick them."""
    selection, _ = _search_scored_table(monkeypatch, _SPAA_MALE_U_TABLE)

    assert selection is not None
    assert selection.formant_ceiling_hz == 5250.0
    assert _SPAA_MALE_U_TABLE[5250][1][1] < 1000.0
    # 6500 Hz (coarse) was scored and excluded.
    assert selection.plausible == selection.evaluated - 1
