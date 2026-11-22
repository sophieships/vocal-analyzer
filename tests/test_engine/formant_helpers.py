"""Shared fake formants for engine behavior tests."""

import numpy as np
import pytest

from vocal_analyzer.engine.formant_analysis import (
    CORRIDOR_CEILINGS_HZ,
    CORRIDOR_COARSE_STRIDE,
    _select_formant_analysis_corridor,
)
from vocal_analyzer.engine.formant_scoring import _TrackScore

_COARSE_CANDIDATE_COUNT = len(range(0, len(CORRIDOR_CEILINGS_HZ), CORRIDOR_COARSE_STRIDE))


def _plausible_score(roughness: float) -> _TrackScore:
    """A track score with the given roughness, adult-typical F1-F3 medians and narrow bandwidths."""
    return _TrackScore(
        roughness=roughness, medians=(500.0, 1500.0, 2500.0), bandwidths=(100.0, 100.0, 100.0)
    )


class _NarrowBandFormant:
    """Fake Burg formant base reporting a narrow 100 Hz bandwidth for every formant."""

    def get_bandwidth_at_time(self, _formant_index: int, _time: float) -> float:
        return 100.0


class _ConstantFormant(_NarrowBandFormant):
    """Fake Burg formant object returning fixed per-index values."""

    def __init__(self, values: dict[int, float]) -> None:
        self.values = values

    def get_value_at_time(self, formant_index: int, _time: float) -> float:
        return self.values.get(formant_index, float("nan"))


class _CeilingFormant(_ConstantFormant):
    """Fake formant that records the ceiling and model order it was analyzed at."""

    def __init__(self, ceiling: float, max_number_of_formants: int = 5) -> None:
        super().__init__({4: 3500.0})
        self.ceiling = ceiling
        self.max_number_of_formants = max_number_of_formants


class _CeilingSound:
    """Fake sound whose Burg analyses carry their ceiling for a scored table."""

    def __init__(self) -> None:
        self.requested_ceilings: list[float] = []
        self.requested_fits: list[tuple[int, float]] = []

    def to_formant_burg(self, **kwargs):
        ceiling = kwargs["maximum_formant"]
        order = kwargs["max_number_of_formants"]
        self.requested_ceilings.append(ceiling)
        self.requested_fits.append((order, ceiling))
        return _CeilingFormant(ceiling, order)


def _search_scored_table(
    monkeypatch: pytest.MonkeyPatch,
    table: dict[int, tuple[float, tuple[float, float, float]]],
    bandwidths: dict[int, tuple[float, float, float]] | None = None,
    *,
    reduced_table: dict[int, tuple[float, tuple[float, float, float]]] | None = None,
    reduced_bandwidths: dict[int, tuple[float, float, float]] | None = None,
    max_number_of_formants: int = 5,
):
    """Run the corridor search with each ceiling's (roughness, medians) from *table*.

    F1-F3 bandwidths come from *bandwidths* and are a narrow 100 Hz for any
    ceiling it leaves out. Fits below *max_number_of_formants* use *reduced_table*
    and *reduced_bandwidths* when *reduced_table* is given.
    """

    def fake_score(formant: _CeilingFormant, _voiced_times) -> _TrackScore:
        ceiling = int(formant.ceiling)
        candidate_table = table
        candidate_bandwidths = bandwidths
        if formant.max_number_of_formants < max_number_of_formants and reduced_table is not None:
            candidate_table = reduced_table
            candidate_bandwidths = reduced_bandwidths
        roughness, medians = candidate_table[ceiling]
        widths = (candidate_bandwidths or {}).get(ceiling, (100.0, 100.0, 100.0))
        return _TrackScore(roughness=roughness, medians=medians, bandwidths=widths)

    monkeypatch.setattr("vocal_analyzer.engine.formant_scoring._score_formant_track", fake_score)
    sound = _CeilingSound()
    selection = _select_formant_analysis_corridor(
        sound,
        np.linspace(0.1, 1.0, 10),
        max_number_of_formants=max_number_of_formants,
    )
    return selection, sound
