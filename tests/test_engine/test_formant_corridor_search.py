"""Tests for coarse-to-fine formant ceiling search."""

import numpy as np
import parselmouth
import pytest

from tests.test_engine.formant_helpers import (
    _COARSE_CANDIDATE_COUNT,
    _NarrowBandFormant,
)
from vocal_analyzer.engine.formant_analysis import (
    CORRIDOR_CEILINGS_HZ,
    CORRIDOR_COARSE_STRIDE,
    _select_formant_analysis_corridor,
)
from vocal_analyzer.engine.formant_scoring import _score_formant_track
from vocal_analyzer.engine.pitch import extract_pitch


class _UnimodalCeilingSound:
    """Fake sound whose per-ceiling roughness is unimodal with a unique minimum.

    Each ``to_formant_burg`` call returns a fresh formant whose frame-to-frame
    roughness grows with ``abs(ceiling - target_ceiling)``, so the roughness
    curve over ``CORRIDOR_CEILINGS_HZ`` has a single global minimum at
    ``target_ceiling``. Every requested ceiling is recorded for memoization
    assertions.
    """

    def __init__(self, target_ceiling: float) -> None:
        self.target_ceiling = target_ceiling
        self.requested_ceilings: list[float] = []

    def to_formant_burg(self, **kwargs):
        ceiling = kwargs["maximum_formant"]
        self.requested_ceilings.append(ceiling)
        amplitude = abs(ceiling - self.target_ceiling)

        class _Formant(_NarrowBandFormant):
            def __init__(self) -> None:
                self._call = 0

            def get_value_at_time(self, formant_index: int, _time: float) -> float:
                self._call += 1
                base = {1: 500.0, 2: 1500.0, 3: 2500.0}.get(formant_index, float("nan"))
                # Alternating deviation of size ``amplitude`` makes the squared
                # frame-to-frame roughness increase monotonically with it. It is
                # symmetric about ``base``, so every ceiling has the same track
                # medians and no identity cost.
                return base + (amplitude if self._call % 2 == 0 else -amplitude)

        return _Formant()


def _full_sweep_winner(sound, voiced_times: np.ndarray) -> float:
    """Exhaustive 9-pass reference: lowest-cost grid ceiling, ascending-order ties."""
    best_ceiling: float | None = None
    best_score = float("inf")
    for ceiling in CORRIDOR_CEILINGS_HZ:
        formant = sound.to_formant_burg(maximum_formant=float(ceiling), max_number_of_formants=5)
        score = _score_formant_track(formant, voiced_times).roughness
        if score < best_score:
            best_score = score
            best_ceiling = float(ceiling)
    assert best_ceiling is not None
    return best_ceiling


@pytest.mark.parametrize("frequency", [110.0, 150.0, 200.0, 250.0, 300.0])
def test_coarse_to_fine_winner_is_always_a_grid_ceiling(frequency: float):
    """The selected ceiling is always one of the original nine grid points."""
    sr = 44100
    t = np.linspace(0, 3, int(sr * 3), endpoint=False)
    samples = (
        np.sin(2 * np.pi * frequency * t)
        + 0.5 * np.sin(2 * np.pi * 2 * frequency * t)
        + 0.3 * np.sin(2 * np.pi * 3 * frequency * t)
    )
    sound = parselmouth.Sound(samples, sampling_frequency=sr)
    _, voiced_info = extract_pitch(sound)

    selection = _select_formant_analysis_corridor(
        sound, voiced_info.voiced_times, max_number_of_formants=5
    )
    assert selection is not None
    assert selection.formant_ceiling_hz in CORRIDOR_CEILINGS_HZ


def test_coarse_to_fine_matches_full_sweep_on_unimodal_scores():
    """On a unimodal roughness curve, coarse-to-fine equals the exhaustive sweep.

    The minimum sits at an odd grid index (5250 Hz) that the coarse pass never
    samples directly, so the refine pass must recover it to match the full
    sweep — and it does.
    """
    target = float(CORRIDOR_CEILINGS_HZ[3])  # 5250 Hz, an un-sampled odd index
    voiced_times = np.linspace(0.1, 1.0, 10)

    coarse = _select_formant_analysis_corridor(
        _UnimodalCeilingSound(target),
        voiced_times,
        max_number_of_formants=5,
    )
    full_winner = _full_sweep_winner(_UnimodalCeilingSound(target), voiced_times)

    assert coarse is not None
    assert coarse.formant_ceiling_hz == target
    assert coarse.formant_ceiling_hz == full_winner


def test_coarse_to_fine_scores_each_ceiling_at_most_once():
    """No ceiling is Burg-analyzed/scored twice, and a successful search stays
    within the coarse pass plus a one-or-two-point refine (fewer than the
    exhaustive nine).

    The at-most-once invariant is structurally guaranteed on the success path
    (coarse indices are even, refine neighbors odd, so the sets are disjoint);
    the ``scored`` memo also serves as the rescue pass's visited-set so a total
    coarse failure never re-Burgs a ceiling either. This test locks the
    observable contract: unique evaluations, bounded count.
    """
    target = float(CORRIDOR_CEILINGS_HZ[3])  # forces an interior refine (two neighbors)
    sound = _UnimodalCeilingSound(target)
    voiced_times = np.linspace(0.1, 1.0, 10)

    selection = _select_formant_analysis_corridor(
        sound,
        voiced_times,
        max_number_of_formants=5,
    )

    assert selection is not None
    assert selection.formant_ceiling_hz in CORRIDOR_CEILINGS_HZ
    # No ceiling evaluated more than once.
    assert len(sound.requested_ceilings) == len(set(sound.requested_ceilings))
    # Coarse pass plus a bounded refine (one or two neighbors), never all nine.
    assert _COARSE_CANDIDATE_COUNT <= len(sound.requested_ceilings) <= _COARSE_CANDIDATE_COUNT + 2
    assert len(sound.requested_ceilings) < len(CORRIDOR_CEILINGS_HZ)


class _TabledScoreSound:
    """Fake sound whose per-ceiling roughness follows a prescribed table.

    Each returned formant produces an alternating deviation of size
    ``table[ceiling]``, so the roughness score is strictly monotonic in the
    table value and exact table ties yield exact score ties.
    """

    def __init__(self, table: dict[float, float]) -> None:
        self.table = table
        self.requested_ceilings: list[float] = []

    def to_formant_burg(self, **kwargs):
        ceiling = kwargs["maximum_formant"]
        self.requested_ceilings.append(ceiling)
        amplitude = self.table[ceiling]

        class _Formant(_NarrowBandFormant):
            def __init__(self) -> None:
                self._call = 0

            def get_value_at_time(self, formant_index: int, _time: float) -> float:
                self._call += 1
                base = {1: 500.0, 2: 1500.0, 3: 2500.0}.get(formant_index, float("nan"))
                return base + (amplitude if self._call % 2 == 0 else -amplitude)

        return _Formant()


def test_coarse_to_fine_breaks_exact_ties_toward_the_lower_ceiling():
    """An exact score tie between the coarse winner and its lower refine
    neighbor resolves to the lower ceiling — matching the exhaustive sweep's
    ascending-order tie-break."""
    # Global minimum tied between grid index 3 (5250 Hz, un-sampled) and
    # index 4 (5500 Hz, the coarse winner).
    amplitudes = [10.0, 10.0, 9.0, 5.0, 5.0, 9.0, 10.0, 10.0, 10.0]
    table = {float(c): a for c, a in zip(CORRIDOR_CEILINGS_HZ, amplitudes, strict=True)}
    voiced_times = np.linspace(0.1, 1.0, 10)

    selection = _select_formant_analysis_corridor(
        _TabledScoreSound(table),
        voiced_times,
        max_number_of_formants=5,
    )
    full_winner = _full_sweep_winner(_TabledScoreSound(table), voiced_times)

    assert selection is not None
    assert selection.formant_ceiling_hz == float(CORRIDOR_CEILINGS_HZ[3])
    assert selection.formant_ceiling_hz == full_winner


def test_coarse_to_fine_survives_refine_neighbor_failure():
    """A refine neighbor that fails keeps the coarse winner instead of
    crashing or discarding the selection."""
    interior_winner = float(CORRIDOR_CEILINGS_HZ[4])  # 5500 Hz, both neighbors refine
    odd_ceilings = {float(c) for i, c in enumerate(CORRIDOR_CEILINGS_HZ) if i % 2}

    class _RefineFailingSound:
        def __init__(self) -> None:
            self.requested_ceilings: list[float] = []

        def to_formant_burg(self, **kwargs):
            ceiling = kwargs["maximum_formant"]
            self.requested_ceilings.append(ceiling)
            if ceiling in odd_ceilings:
                raise parselmouth.PraatError("refine neighbor blew up")
            amplitude = abs(ceiling - interior_winner)

            class _Formant(_NarrowBandFormant):
                def __init__(self) -> None:
                    self._call = 0

                def get_value_at_time(self, formant_index: int, _time: float) -> float:
                    self._call += 1
                    base = {1: 500.0, 2: 1500.0, 3: 2500.0}.get(formant_index, float("nan"))
                    return base + (amplitude if self._call % 2 == 0 else -amplitude)

            return _Formant()

    selection = _select_formant_analysis_corridor(
        _RefineFailingSound(),
        np.linspace(0.1, 1.0, 10),
        max_number_of_formants=5,
    )

    assert selection is not None
    assert selection.formant_ceiling_hz == interior_winner


def test_coarse_to_fine_rescues_odd_ceilings_when_all_coarse_fail():
    """If every coarse (even-index) ceiling fails, the rescue pass still finds
    a valid un-sampled ceiling instead of giving up — preserving the exhaustive
    sweep's contract — and no ceiling is Burg-analyzed twice."""
    coarse_ceilings = {
        float(CORRIDOR_CEILINGS_HZ[i])
        for i in range(0, len(CORRIDOR_CEILINGS_HZ), CORRIDOR_COARSE_STRIDE)
    }

    class _CoarseFailingSound:
        def __init__(self) -> None:
            self.requested_ceilings: list[float] = []

        def to_formant_burg(self, **kwargs):
            ceiling = kwargs["maximum_formant"]
            self.requested_ceilings.append(ceiling)
            if ceiling in coarse_ceilings:
                raise parselmouth.PraatError("coarse candidate blew up")

            class _Formant(_NarrowBandFormant):
                def get_value_at_time(self, formant_index: int, _time: float) -> float:
                    return {1: 500.0, 2: 1500.0, 3: 2500.0}.get(formant_index, float("nan"))

            return _Formant()

    sound = _CoarseFailingSound()
    selection = _select_formant_analysis_corridor(
        sound,
        np.array([0.1, 0.2]),
        max_number_of_formants=5,
    )

    assert selection is not None
    # Constant scores tie across the surviving odd ceilings; the ascending
    # tie-break picks the lowest, 4750 Hz (grid index 1).
    assert selection.formant_ceiling_hz == float(CORRIDOR_CEILINGS_HZ[1])
    # All nine ceilings were attempted, each exactly once.
    assert sorted(sound.requested_ceilings) == sorted(float(c) for c in CORRIDOR_CEILINGS_HZ)
