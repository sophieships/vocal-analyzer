"""Tests for formant track scoring."""

import numpy as np

from tests.test_engine.formant_helpers import (
    _NarrowBandFormant,
)
from vocal_analyzer.engine.formant_scoring import _score_formant_track


def test_score_formant_track_penalizes_nan_values():
    """Formant tracks with NaN values should score worse than clean tracks."""
    import math

    class _CleanFormant(_NarrowBandFormant):
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            return {1: 500.0, 2: 1600.0, 3: 2800.0}[formant_index]

    class _NanFormant(_NarrowBandFormant):
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            return float("nan")

    times = np.array([0.1, 0.2, 0.3])
    clean_score = _score_formant_track(_CleanFormant(), times).roughness
    nan_score = _score_formant_track(_NanFormant(), times).roughness
    assert math.isfinite(clean_score)
    assert nan_score > clean_score


def test_corridor_score_prefers_smoother_tracks():
    """A formant track with jumps should score worse than a smooth one."""

    class _SmoothFormant(_NarrowBandFormant):
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            base = {1: 500.0, 2: 1600.0, 3: 2800.0}[formant_index]
            return base + _time * 10  # slow drift

    class _JumpyFormant(_NarrowBandFormant):
        def __init__(self):
            self._call = 0

        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            self._call += 1
            base = {1: 500.0, 2: 1600.0, 3: 2800.0}[formant_index]
            return base + (500 if self._call % 2 == 0 else 0)

    times = np.linspace(0.1, 1.0, 20)
    smooth_score = _score_formant_track(_SmoothFormant(), times).roughness
    jumpy_score = _score_formant_track(_JumpyFormant(), times).roughness
    assert smooth_score < jumpy_score


def test_score_formant_track_normalizes_out_the_per_formant_magnitude_bias():
    """Per-formant normalization removes the raw-Hz lower-ceiling bias (#432).

    Two candidate analyses are compared frame-for-frame:

    * ``HIGH`` — correct-scale formants that are *smooth* in relative terms
      (each formant wobbles ~5 % around its median).
    * ``LOW`` — the same shape compressed toward lower absolute frequencies
      (as a lower Burg ceiling would do) and genuinely *rougher* in relative
      terms (~7-8 % wobble), yet with **smaller absolute** Hz jumps.

    The raw-Hz squared-diff cost (the pre-#432 behavior) wrongly prefers
    ``LOW`` because its absolute jumps are smaller; the median-normalized cost
    correctly prefers the relatively smoother ``HIGH`` track.
    """

    class _TrackFormant(_NarrowBandFormant):
        """Fake ``parselmouth.Formant`` replaying per-index value arrays by frame."""

        def __init__(self, tracks: dict[int, list[float]]):
            self._tracks = tracks
            self._time_index: dict[float, int] = {}

        def get_value_at_time(self, formant_index: int, time: float) -> float:
            # Map each distinct timestamp to a stable frame index so repeated
            # per-formant sweeps read the same frame.
            idx = self._time_index.setdefault(time, len(self._time_index) % 6)
            return self._tracks[formant_index][idx]

    def _raw_hz_cost(formant: _TrackFormant, times: np.ndarray) -> float:
        cost = 0.0
        for fi in (1, 2, 3):
            values = np.array([formant.get_value_at_time(fi, t) for t in times])
            cost += float(np.sum(np.diff(values) ** 2))
        return cost

    # Six frames, alternating high/low around each formant's median.
    high = _TrackFormant(
        {
            1: [820, 780, 820, 780, 820, 780],  # median 800, |Δ|=40  (5.0 %)
            2: [1850, 1750, 1850, 1750, 1850, 1750],  # median 1800, |Δ|=100 (5.6 %)
            3: [2960, 2840, 2960, 2840, 2960, 2840],  # median 2900, |Δ|=120 (4.1 %)
        }
    )
    low = _TrackFormant(
        {
            1: [415, 385, 415, 385, 415, 385],  # median 400, |Δ|=30  (7.5 %)
            2: [935, 865, 935, 865, 935, 865],  # median 900, |Δ|=70  (7.8 %)
            3: [1445, 1355, 1445, 1355, 1445, 1355],  # median 1400, |Δ|=90 (6.4 %)
        }
    )
    times = np.linspace(0.1, 0.6, 6)

    # Pre-#432 raw-Hz cost picks the wrong (relatively rougher) LOW candidate…
    assert _raw_hz_cost(low, times) < _raw_hz_cost(high, times)
    # …while the shipped median-normalized cost picks the smoother HIGH one.
    assert _score_formant_track(high, times).roughness < _score_formant_track(low, times).roughness


def test_score_formant_track_prefers_honest_nan_over_spurious_spike():
    """A #421-shaped spurious finite spike must lose to an honest NaN frame.

    Candidate ``SPIKY`` has zero NaNs but fabricates one out-of-band F3
    reading (14050.9 Hz — the observed #421 value — against a ~2.8 kHz
    track); candidate ``HONEST`` reports NaN for that same frame and is
    otherwise identical. With the NaN penalty rebalanced into the normalized
    regime (4.0 ~ a transient spike to ~2.4x the median), the spike's ~32-unit
    relative roughness must outweigh the single NaN penalty, so the honest
    candidate wins — the guarantee the corridor relies on instead of reusing
    ``is_formant_within_ceiling`` during scoring.
    """

    class _FrameFormant(_NarrowBandFormant):
        """Fake ``parselmouth.Formant`` replaying per-index value arrays by frame."""

        def __init__(self, tracks: dict[int, list[float]]):
            self._tracks = tracks
            self._time_index: dict[float, int] = {}

        def get_value_at_time(self, formant_index: int, time: float) -> float:
            idx = self._time_index.setdefault(time, len(self._time_index) % 6)
            return self._tracks[formant_index][idx]

    f1 = [500.0] * 6
    f2 = [1600.0] * 6
    spiky = _FrameFormant({1: f1, 2: f2, 3: [2800.0, 2800.0, 14050.9, 2800.0, 2800.0, 2800.0]})
    honest = _FrameFormant(
        {1: f1, 2: f2, 3: [2800.0, 2800.0, float("nan"), 2800.0, 2800.0, 2800.0]}
    )
    times = np.linspace(0.1, 0.6, 6)

    assert (
        _score_formant_track(honest, times).roughness < _score_formant_track(spiky, times).roughness
    )


def test_score_formant_track_degenerate_median_contributes_zero_roughness():
    """A non-positive-median track adds no roughness (but NaNs still count).

    Raw-Hz roughness from a degenerate track would not be commensurable with
    the normalized costs of sibling candidates, so it is dropped entirely.
    """

    class _DegenerateF3(_NarrowBandFormant):
        def __init__(self):
            self._time_index: dict[float, int] = {}

        def get_value_at_time(self, formant_index: int, time: float) -> float:
            idx = self._time_index.setdefault(time, len(self._time_index) % 4)
            if formant_index == 3:
                # Median 0.0 (non-positive) with nonzero raw diffs.
                return [-50.0, 50.0, -50.0, 50.0][idx]
            return {1: 500.0, 2: 1600.0}[formant_index]

    times = np.linspace(0.1, 0.4, 4)
    # F1/F2 are constant (zero roughness) and F3's degenerate track must
    # contribute nothing, so the total cost is exactly 0.0.
    assert _score_formant_track(_DegenerateF3(), times).roughness == 0.0


def test_score_formant_track_returns_zero_for_empty_voiced_times():
    """Scoring with no voiced times returns zero cost."""

    class _FakeFormant(_NarrowBandFormant):
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            return 500.0

    assert _score_formant_track(_FakeFormant(), np.array([])).roughness == 0.0


def test_score_formant_track_with_partial_nan_values():
    """Partial NaN values accumulate penalty alongside valid-frame roughness cost."""
    from vocal_analyzer.engine.formant_scoring import FORMANT_TRACK_NAN_PENALTY

    class _PartialNanFormant(_NarrowBandFormant):
        def __init__(self):
            self._calls: dict[int, int] = {}

        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            self._calls[formant_index] = self._calls.get(formant_index, 0) + 1
            if formant_index == 2 and self._calls[formant_index] == 2:
                return float("nan")
            return {1: 500.0, 2: 1600.0, 3: 2800.0}[formant_index]

    times = np.array([0.1, 0.2, 0.3])
    score = _score_formant_track(_PartialNanFormant(), times).roughness
    assert score >= FORMANT_TRACK_NAN_PENALTY
    assert score < 2 * FORMANT_TRACK_NAN_PENALTY


def test_score_formant_track_takes_bandwidth_median_over_defined_frames():
    """A frame where the formant is undefined does not contribute its bandwidth."""

    class _Formant:
        def get_value_at_time(self, formant_index: int, time: float) -> float:
            return float("nan") if time == 0.2 else 500.0 * formant_index

        def get_bandwidth_at_time(self, formant_index: int, time: float) -> float:
            return {0.1: 80.0, 0.2: 5000.0, 0.3: 120.0}[time] * formant_index

    track = _score_formant_track(_Formant(), np.array([0.1, 0.2, 0.3]))

    assert track.bandwidths == (100.0, 200.0, 300.0)


def test_score_formant_track_has_no_bandwidth_median_when_a_defined_frame_lacks_one():
    class _Formant:
        def get_value_at_time(self, formant_index: int, time: float) -> float:
            return 500.0 * formant_index

        def get_bandwidth_at_time(self, formant_index: int, time: float) -> float:
            return float("nan") if (formant_index, time) == (2, 0.2) else 100.0

    track = _score_formant_track(_Formant(), np.array([0.1, 0.2, 0.3]))

    assert track.bandwidths[0] == 100.0
    assert np.isnan(track.bandwidths[1])
    assert track.bandwidths[2] == 100.0
