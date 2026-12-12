"""Tests for formant preparation and candidate failures."""

import logging

import numpy as np
import parselmouth
import pytest

from tests.test_engine.formant_helpers import (
    _COARSE_CANDIDATE_COUNT,
    _NarrowBandFormant,
    _plausible_score,
)
from vocal_analyzer.engine.formant_analysis import (
    CORRIDOR_CEILINGS_HZ,
    CORRIDOR_COARSE_STRIDE,
    PreparedFormantAnalysis,
    _select_formant_analysis_corridor,
    prepare_formant_analysis,
    select_formant_ceiling,
)
from vocal_analyzer.engine.formant_scoring import _TrackScore
from vocal_analyzer.engine.formants import (
    extract_formants,
)
from vocal_analyzer.engine.pitch import extract_pitch


def test_corridor_with_explicit_max_formant_bypasses_search(sine_200hz: parselmouth.Sound):
    _, voiced_info = extract_pitch(sine_200hz)
    result = extract_formants(
        sine_200hz, voiced_info=voiced_info, max_formant=5100.0, optimize_ceiling=True
    )
    assert result.formant_ceiling_hz == 5100.0


def test_select_formant_analysis_corridor_returns_none_when_all_candidates_fail(
    caplog: pytest.LogCaptureFixture,
):
    class _FakeSound:
        def to_formant_burg(self, **_kwargs):
            raise parselmouth.PraatError("boom")

    with caplog.at_level(logging.DEBUG):
        selection = _select_formant_analysis_corridor(
            _FakeSound(),
            np.array([0.1, 0.2]),
            max_number_of_formants=7,
        )

    assert selection is None
    assert "Corridor candidate 4500 Hz failed during Burg analysis." in caplog.text
    # When every coarse candidate fails, the rescue pass tries the remaining
    # un-sampled ceilings, so total failure means all nine were attempted.
    assert (
        f"Corridor ceiling search failed for all {len(CORRIDOR_CEILINGS_HZ)} candidates."
        in caplog.text
    )


def test_select_formant_analysis_corridor_skips_candidate_on_scoring_value_error(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    # A ``ValueError`` raised while scoring a candidate is an expected,
    # per-candidate failure: that ceiling is skipped (warning logged) and the
    # search keeps trying the remaining candidates rather than aborting.
    class _FakeFormant(_NarrowBandFormant):
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            return {1: 500.0, 2: 1500.0, 3: 2500.0}[formant_index]

    class _FakeSound:
        def to_formant_burg(self, **_kwargs):
            return _FakeFormant()

    raised = {"count": 0}

    def fake_score(_formant, _voiced_times) -> _TrackScore:
        raised["count"] += 1
        raise ValueError("degenerate scoring array")

    monkeypatch.setattr("vocal_analyzer.engine.formant_scoring._score_formant_track", fake_score)

    with caplog.at_level(logging.WARNING):
        selection = _select_formant_analysis_corridor(
            _FakeSound(),
            np.array([0.1, 0.2]),
            max_number_of_formants=7,
        )

    assert selection is None
    # Every candidate was attempted, not just the first: all coarse candidates
    # fail, then the rescue pass tries the remaining un-sampled ceilings.
    assert raised["count"] == len(CORRIDOR_CEILINGS_HZ)
    assert "Corridor candidate 4500 Hz failed during scoring." in caplog.text


def test_select_formant_analysis_corridor_propagates_unexpected_scoring_error(
    monkeypatch: pytest.MonkeyPatch,
):
    # A ``RuntimeError`` (or any non-``ValueError``/non-``PraatError``) from
    # scoring is unexpected and must propagate rather than be swallowed as a
    # benign "candidate skipped".
    class _FakeFormant(_NarrowBandFormant):
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            return {1: 500.0, 2: 1500.0, 3: 2500.0}[formant_index]

    class _FakeSound:
        def to_formant_burg(self, **_kwargs):
            return _FakeFormant()

    def fake_score(_formant, _voiced_times) -> _TrackScore:
        raise RuntimeError("unexpected scoring failure")

    monkeypatch.setattr("vocal_analyzer.engine.formant_scoring._score_formant_track", fake_score)

    with pytest.raises(RuntimeError, match="unexpected scoring failure"):
        _select_formant_analysis_corridor(
            _FakeSound(),
            np.array([0.1, 0.2]),
            max_number_of_formants=7,
        )


def test_select_formant_analysis_corridor_skips_candidate_on_scoring_praat_error(
    monkeypatch: pytest.MonkeyPatch,
):
    # ``_score_formant_track`` calls ``Formant.get_value_at_time``, which can
    # raise ``parselmouth.PraatError``. A Praat failure *during scoring* (not
    # just during Burg analysis) is still a per-candidate problem: the candidate
    # is skipped and a later valid candidate can still win, rather than the
    # whole corridor search aborting.
    class _FakeFormant(_NarrowBandFormant):
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            return {1: 500.0, 2: 1500.0, 3: 2500.0}[formant_index]

    class _FakeSound:
        def to_formant_burg(self, **_kwargs):
            return _FakeFormant()

    call = {"n": 0}

    def fake_score(_formant, _voiced_times) -> _TrackScore:
        call["n"] += 1
        if call["n"] == 1:
            raise parselmouth.PraatError("scoring blew up in Praat")
        # Later candidates succeed with strictly descending cost, so each newly
        # evaluated ceiling beats the previous best; the last one scored wins.
        return _plausible_score(float(10 - call["n"]))

    monkeypatch.setattr("vocal_analyzer.engine.formant_scoring._score_formant_track", fake_score)

    selection = _select_formant_analysis_corridor(
        _FakeSound(),
        np.array([0.1, 0.2]),
        max_number_of_formants=7,
    )

    # The first candidate's Praat scoring failure was survived; a later
    # candidate still produced a winning selection. With descending cost the
    # coarse winner is the top ceiling (6500 Hz), and the refine pass then
    # scores its un-sampled lower neighbor (6250 Hz), which is cheaper still
    # and wins.
    assert selection is not None
    assert selection.formant_ceiling_hz == float(CORRIDOR_CEILINGS_HZ[-2])


def test_select_formant_analysis_corridor_recovers_after_value_error(
    monkeypatch: pytest.MonkeyPatch,
):
    # A ``ValueError`` on one candidate is skipped, and a later finite-scoring
    # candidate still wins — proving the loop recovers rather than merely not
    # aborting. Guards against a regression that drops the winning candidate
    # after any per-candidate scoring failure.
    class _FakeFormant(_NarrowBandFormant):
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            return {1: 500.0, 2: 1500.0, 3: 2500.0}[formant_index]

    class _FakeSound:
        def to_formant_burg(self, **_kwargs):
            return _FakeFormant()

    call = {"n": 0}

    def fake_score(_formant, _voiced_times) -> _TrackScore:
        call["n"] += 1
        if call["n"] == 1:
            raise ValueError("degenerate scoring array")
        return _plausible_score(float(call["n"]))  # ascending cost: the first survivor wins

    monkeypatch.setattr("vocal_analyzer.engine.formant_scoring._score_formant_track", fake_score)

    selection = _select_formant_analysis_corridor(
        _FakeSound(),
        np.array([0.1, 0.2]),
        max_number_of_formants=7,
    )

    assert selection is not None
    # With ascending cost the first surviving coarse candidate — the second
    # coarse point (5000 Hz, grid index 2; the first coarse point at 4500 Hz
    # raised) — is the lowest-cost survivor; refine neighbors score higher and
    # do not displace it.
    assert selection.formant_ceiling_hz == float(CORRIDOR_CEILINGS_HZ[CORRIDOR_COARSE_STRIDE])


def test_corridor_threads_max_number_of_formants():
    calls: list[int] = []

    class _FakeFormant(_NarrowBandFormant):
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            return {1: 500.0, 2: 1500.0, 3: 2500.0}[formant_index]

    class _FakeSound:
        def to_formant_burg(self, **kwargs):
            calls.append(kwargs["max_number_of_formants"])
            return _FakeFormant()

    selection = _select_formant_analysis_corridor(
        _FakeSound(),
        np.array([0.1, 0.2]),
        max_number_of_formants=7,
    )

    assert selection is not None
    # Every Burg call threads the requested formant count. With tied (constant,
    # zero-roughness) scores the coarse winner is the first grid point, so the
    # refine pass adds a single lower-neighbor evaluation on top of the coarse
    # pass.
    assert calls == [7] * (_COARSE_CANDIDATE_COUNT + 1)


def test_prepare_formant_analysis_reuses_winning_corridor_formant(
    caplog: pytest.LogCaptureFixture,
):
    call_count = 0

    class _FakeFormant(_NarrowBandFormant):
        def __init__(self, ceiling: float):
            self.ceiling = ceiling

        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            return {
                1: 500.0,
                2: 1500.0,
                3: 2500.0,
            }[formant_index]

    class _FakeSound:
        def to_formant_burg(self, **kwargs):
            nonlocal call_count
            call_count += 1
            return _FakeFormant(kwargs["maximum_formant"])

    with caplog.at_level(logging.INFO):
        analysis = prepare_formant_analysis(
            _FakeSound(),
            optimize_ceiling=True,
            voiced_times=np.array([0.1, 0.2]),
            max_number_of_formants=7,
        )

    # Coarse-to-fine: the constant (tied) scores make the first grid point the
    # coarse winner, so only the coarse pass plus one refine neighbor run —
    # fewer Burg calls than the exhaustive nine.
    assert call_count == _COARSE_CANDIDATE_COUNT + 1
    assert analysis.formant_ceiling_hz == 4500.0
    assert analysis.formant.ceiling == 4500.0
    assert "Corridor ceiling search selected 4500 Hz" in caplog.text


def test_prepare_formant_analysis_skips_corridor_when_voiced_times_missing(
    caplog: pytest.LogCaptureFixture,
):
    class _FakeFormant(_NarrowBandFormant):
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            return {1: 500.0, 2: 1500.0, 3: 2500.0, 4: 3500.0}[formant_index]

    class _FakeSound:
        def to_formant_burg(self, **_kwargs):
            return _FakeFormant()

    with caplog.at_level(logging.INFO):
        analysis = prepare_formant_analysis(
            _FakeSound(),
            pitch_median_hz=160.0,
            optimize_ceiling=True,
            voiced_times=None,
        )

    assert analysis.formant_ceiling_hz == 5250.0
    assert "Skipping corridor ceiling optimization: voiced_times unavailable" in caplog.text


def test_prepare_formant_analysis_skips_corridor_for_single_voiced_time(
    caplog: pytest.LogCaptureFixture,
):
    class _FakeFormant(_NarrowBandFormant):
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            return {1: 500.0, 2: 1500.0, 3: 2500.0, 4: 3500.0}[formant_index]

    class _FakeSound:
        def to_formant_burg(self, **_kwargs):
            return _FakeFormant()

    with caplog.at_level(logging.INFO):
        analysis = prepare_formant_analysis(
            _FakeSound(),
            pitch_median_hz=160.0,
            optimize_ceiling=True,
            voiced_times=np.array([0.5]),
        )

    assert analysis.formant_ceiling_hz == 5250.0
    assert (
        "Skipping corridor ceiling optimization: need at least 2 voiced time points" in caplog.text
    )


def test_prepare_formant_analysis_falls_back_to_heuristic_after_corridor_failure(
    caplog: pytest.LogCaptureFixture,
):
    """When all corridor candidates fail, prepare_formant_analysis falls back to heuristic."""
    burg_calls: list[float] = []

    class _FakeFormant(_NarrowBandFormant):
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            return {1: 500.0, 2: 1500.0, 3: 2500.0, 4: 3500.0}[formant_index]

    class _FakeSound:
        def to_formant_burg(self, **kwargs):
            ceiling = kwargs["maximum_formant"]
            burg_calls.append(ceiling)
            # Fail during the corridor phase (all coarse candidates, then all
            # rescue candidates — nine in total), then succeed on the heuristic
            # fallback call.
            if len(burg_calls) <= len(CORRIDOR_CEILINGS_HZ):
                raise parselmouth.PraatError("boom")
            return _FakeFormant()

    with caplog.at_level(logging.INFO):
        analysis = prepare_formant_analysis(
            _FakeSound(),
            pitch_median_hz=160.0,
            optimize_ceiling=True,
            voiced_times=np.array([0.1, 0.2, 0.3]),
        )

    assert analysis.formant_ceiling_hz == 5250.0
    assert "Falling back to heuristic formant ceiling after corridor failure." in caplog.text
    assert len(burg_calls) == len(CORRIDOR_CEILINGS_HZ) + 1


def test_prepare_formant_analysis_logs_and_reraises_praat_errors(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class _FakeSound:
        def to_formant_burg(self, **_kwargs):
            raise parselmouth.PraatError("burg exploded")

    with caplog.at_level(logging.WARNING), pytest.raises(parselmouth.PraatError):
        prepare_formant_analysis(_FakeSound(), pitch_median_hz=160.0)

    assert "Burg formant analysis failed at 5250 Hz ceiling." in caplog.text


@pytest.mark.parametrize("ceiling_hz", [float("nan"), float("inf"), float("-inf"), 0.0, -1.0])
def test_select_formant_ceiling_rejects_invalid_override(ceiling_hz: float) -> None:
    with pytest.raises(ValueError, match="max_formant must be positive"):
        select_formant_ceiling(200.0, max_formant=ceiling_hz)


@pytest.mark.parametrize("ceiling_hz", [float("nan"), float("inf"), float("-inf"), 0.0, -1.0])
def test_prepared_analysis_rejects_an_invalid_ceiling(
    sine_200hz: parselmouth.Sound, ceiling_hz: float
):
    formant = sine_200hz.to_formant_burg(maximum_formant=5500.0)

    with pytest.raises(ValueError, match="formant_ceiling_hz must be positive"):
        PreparedFormantAnalysis(formant=formant, formant_ceiling_hz=ceiling_hz)


def test_formant_ceiling_rejects_booleans():
    from pydantic import ValidationError

    from vocal_analyzer.engine.formant_analysis import validate_formant_ceiling
    from vocal_analyzer.web.dto.analysis_settings import AnalysisSettings

    for flag in (True, False):
        with pytest.raises(ValueError, match="positive and finite"):
            validate_formant_ceiling(flag, name="max_formant")
        with pytest.raises(ValidationError):
            AnalysisSettings.model_validate({"max_formant_hz": flag})
