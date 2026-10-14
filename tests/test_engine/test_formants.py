"""Tests for formant extraction."""

import logging

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine import formants as formants_module
from vocal_analyzer.engine.formant_analysis import (
    CORRIDOR_CEILINGS_HZ,
    CORRIDOR_COARSE_STRIDE,
    PreparedFormantAnalysis,
    _score_formant_track,
    _select_formant_analysis_corridor,
    _TrackScore,
    is_formant_within_ceiling,
    prepare_formant_analysis,
    select_formant_ceiling,
    select_formant_ceiling_corridor,
)
from vocal_analyzer.engine.formants import (
    _compute_formant_dispersion_hz,
    _dispersion_and_vtl,
    extract_formants,
    extract_whole_recording_formants,
)
from vocal_analyzer.engine.pitch import VoicedFrameInfo, extract_pitch
from vocal_analyzer.models.timeline import AlignedVowelSegment

# Number of Burg evaluations in the coarse pass (every ``CORRIDOR_COARSE_STRIDE``-th
# grid point). The refine pass adds one or two more, bracketing the coarse winner.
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


@pytest.mark.parametrize(
    ("value", "ceiling", "expected"),
    [
        (2500.0, 6500.0, True),  # ordinary in-band F3
        (6500.0, 6500.0, True),  # exactly at the ceiling is still usable
        (14050.9, 6500.0, False),  # the #421 out-of-band leak
        (float("nan"), 6500.0, False),  # undefined reading
        (float("inf"), 6500.0, False),  # stricter than the old `not isnan`
        (0.0, 6500.0, False),  # a non-positive frequency is never a formant
        (-100.0, 6500.0, False),
    ],
)
def test_is_formant_within_ceiling(value: float, ceiling: float, expected: bool) -> None:
    assert is_formant_within_ceiling(value, ceiling) is expected


@pytest.mark.parametrize(("ceiling", "f3"), [(6500.0, 0.0), (15000.0, 14050.9)])
def test_whole_recording_drops_out_of_band_formant(ceiling: float, f3: float) -> None:
    voiced_info = VoicedFrameInfo(
        voiced_times=np.arange(0.0, 0.1, 0.005),
        voiced_mask=np.array([True] * 20),
        total_frames=20,
    )
    result = extract_whole_recording_formants(
        voiced_info,
        analysis=PreparedFormantAnalysis(
            formant=_ConstantFormant({1: 500.0, 2: 1500.0, 3: 14050.9}),  # type: ignore[arg-type]
            formant_ceiling_hz=ceiling,
        ),
    )
    assert result.f1_median == 500.0
    assert result.f3_median == f3


def test_whole_recording_warns_on_out_of_band(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Dropping an impossible reading is logged once per extraction, so a
    systematically broken engine build stays visible (issue #421)."""
    voiced_info = VoicedFrameInfo(
        voiced_times=np.arange(0.0, 0.1, 0.005),
        voiced_mask=np.array([True] * 20),
        total_frames=20,
    )
    values = {1: 500.0, 2: 1500.0, 3: 14050.9}

    with caplog.at_level(logging.WARNING, logger="vocal_analyzer.engine.formants"):
        extract_whole_recording_formants(
            voiced_info,
            analysis=PreparedFormantAnalysis(
                formant=_ConstantFormant(values),  # type: ignore[arg-type]
                formant_ceiling_hz=6500.0,
            ),
        )
    assert "out-of-band" in caplog.text

    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="vocal_analyzer.engine.formants"):
        extract_whole_recording_formants(
            voiced_info,
            analysis=PreparedFormantAnalysis(
                formant=_ConstantFormant(values),  # type: ignore[arg-type]
                formant_ceiling_hz=15000.0,
            ),
        )
    assert "out-of-band" not in caplog.text


def test_formants_with_voiced_frames(sine_200hz: parselmouth.Sound):
    _, voiced_info = extract_pitch(sine_200hz)
    result = extract_formants(
        sine_200hz,
        voiced_info=voiced_info,
        optimize_ceiling=False,
    )
    assert result.whole_recording is not None
    # A sine wave won't have realistic formants, but voiced frames must yield a
    # positive F1 median (the 0.0 fallback only fires when nothing is voiced).
    assert result.num_voiced_frames > 0
    assert result.f1_median > 0
    assert result.formant_ceiling_hz == 5500.0


def test_formants_ignore_silent_gap_when_aggregating_voiced_frames() -> None:
    sr = 16_000
    freq = 180.0

    def _voiced(duration: float) -> np.ndarray:
        t = np.linspace(0, duration, int(sr * duration), endpoint=False)
        return 0.3 * np.sin(2 * np.pi * freq * t)

    voiced_only = parselmouth.Sound(
        np.concatenate((_voiced(1.0), _voiced(1.0))),
        sampling_frequency=sr,
    )
    voiced_with_gap = parselmouth.Sound(
        np.concatenate((_voiced(1.0), np.zeros(sr), _voiced(1.0))),
        sampling_frequency=sr,
    )

    voiced_only_pitch, voiced_only_info = extract_pitch(voiced_only, adaptive=False)
    gap_pitch, gap_info = extract_pitch(voiced_with_gap, adaptive=False)

    voiced_only_formants = extract_formants(
        voiced_only,
        voiced_info=voiced_only_info,
        optimize_ceiling=False,
    ).whole_recording
    gap_formants = extract_formants(
        voiced_with_gap,
        voiced_info=gap_info,
        optimize_ceiling=False,
    ).whole_recording

    assert voiced_only_formants is not None
    assert gap_formants is not None
    assert gap_pitch.percentage_voiced < voiced_only_pitch.percentage_voiced
    assert gap_formants.f1_median == pytest.approx(voiced_only_formants.f1_median, abs=0.1)
    assert gap_formants.f2_median == pytest.approx(voiced_only_formants.f2_median, abs=0.1)
    assert gap_formants.f3_median == pytest.approx(voiced_only_formants.f3_median, abs=2.0)


def test_formants_whole_mode_only_returns_whole_recording(sine_200hz: parselmouth.Sound):
    _, voiced_info = extract_pitch(sine_200hz)
    result = extract_formants(sine_200hz, voiced_info=voiced_info, mode="whole")
    assert result.whole_recording is not None
    assert result.per_vowel is None


def test_formants_per_vowel_mode_skips_whole_recording(sine_200hz: parselmouth.Sound):
    _, voiced_info = extract_pitch(sine_200hz)
    result = extract_formants(sine_200hz, voiced_info=voiced_info, mode="per_vowel")
    assert result.whole_recording is None


def test_formants_with_no_voiced_frames(silence: parselmouth.Sound):
    empty_info = VoicedFrameInfo(
        voiced_times=np.array([]),
        voiced_mask=np.array([]),
        total_frames=0,
    )
    result = extract_formants(silence, voiced_info=empty_info)
    assert result.whole_recording is not None
    assert result.f1_median == 0.0
    assert result.f2_median == 0.0
    assert result.f3_median == 0.0
    assert result.num_voiced_frames == 0
    assert result.formant_ceiling_hz == 5500.0


def test_extract_formants_rejects_invalid_mode(sine_200hz: parselmouth.Sound):
    _, voiced_info = extract_pitch(sine_200hz)

    with pytest.raises(ValueError, match="Unsupported formant mode"):
        extract_formants(sine_200hz, voiced_info=voiced_info, mode="banana")  # type: ignore[arg-type]


def test_extract_formants_falls_back_when_per_vowel_detection_raises_praat_error(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    _, voiced_info = extract_pitch(sine_200hz)

    def _boom(*_args, **_kwargs):
        raise parselmouth.PraatError("degenerate audio")

    monkeypatch.setattr(formants_module, "detect_vowel_segments", _boom)

    with caplog.at_level(logging.WARNING):
        result = extract_formants(sine_200hz, voiced_info=voiced_info, mode="both")

    assert result.whole_recording is not None
    assert result.per_vowel is None
    assert "Per-vowel formant analysis unavailable" in caplog.text


def test_extract_formants_logs_when_no_usable_vowel_segments_are_found(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    _, voiced_info = extract_pitch(sine_200hz)

    monkeypatch.setattr(formants_module, "detect_vowel_segments", lambda *_args, **_kwargs: [])

    with caplog.at_level(logging.INFO):
        result = extract_formants(sine_200hz, voiced_info=voiced_info, mode="per_vowel")

    assert result.whole_recording is None
    assert result.per_vowel is None
    assert "Per-vowel formant analysis found no usable vowel segments." in caplog.text


def test_extract_formants_populates_per_vowel_evidence(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
):
    from vocal_analyzer.models.results import VowelSegment

    _, voiced_info = extract_pitch(sine_200hz)
    fake_segments = [
        VowelSegment(
            start_time=0.1,
            end_time=0.2,
            duration=0.1,
            f1=500.0,
            f2=1600.0,
            f3=2800.0,
            stability_score=0.8,
            vowel_class="open",
        ),
        VowelSegment(
            start_time=0.3,
            end_time=0.45,
            duration=0.15,
            f1=330.0,
            f2=2200.0,
            f3=2900.0,
            stability_score=0.6,
            vowel_class="close-front",
        ),
    ]
    monkeypatch.setattr(
        formants_module,
        "detect_vowel_segments",
        lambda *_args, **_kwargs: fake_segments,
    )

    result = extract_formants(sine_200hz, voiced_info=voiced_info, mode="per_vowel")
    assert result.per_vowel is not None
    evidence = result.per_vowel.evidence
    assert evidence is not None
    assert evidence.segment_count == 2
    assert evidence.vowel_class_count == 2
    assert evidence.mean_stability == pytest.approx(0.7)
    assert evidence.language_model == "english_heuristic"


def test_extract_formants_uses_aligned_vowels_when_available():
    class _FakeFormant(_NarrowBandFormant):
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            values = {1: 500.0, 2: 1600.0, 3: 2800.0, 4: 3600.0}
            return values[formant_index]

    class _FakeSound:
        def get_total_duration(self) -> float:
            return 1.0

    voiced_info = VoicedFrameInfo(
        voiced_times=np.arange(0.1, 0.31, 0.01),
        voiced_mask=np.array([True] * 21),
        total_frames=21,
    )
    analysis = formants_module.PreparedFormantAnalysis(
        formant=_FakeFormant(),
        formant_ceiling_hz=5500.0,
    )
    aligned_vowels = [
        AlignedVowelSegment(
            label="AA",
            start=0.1,
            end=0.3,
            vowel_class="open",
        )
    ]

    result = formants_module.extract_formants(
        _FakeSound(),
        voiced_info=voiced_info,
        mode="both",
        analysis=analysis,
        aligned_vowel_segments=aligned_vowels,
    )

    assert result.whole_recording is not None
    assert result.primary_source() == "whole-recording"
    assert result.per_vowel is not None
    assert result.per_vowel.evidence is not None
    assert result.per_vowel.evidence.language_model == "aligned_vowel_segments"
    assert result.per_vowel.vowel_segments[0].vowel_class == "open"
    assert result.per_vowel.aggregate.f1_median == 500.0


def test_extract_formants_mode_both_reuses_one_burg_analysis(monkeypatch: pytest.MonkeyPatch):
    call_count = 0

    class _FakeFormant(_NarrowBandFormant):
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            values = {1: 500.0, 2: 1600.0, 3: 2800.0, 4: 3600.0}
            return values[formant_index]

    class _FakeSound:
        def to_formant_burg(self, **_kwargs):
            nonlocal call_count
            call_count += 1
            return _FakeFormant()

        def to_intensity(self, minimum_pitch: float = 75.0):
            return parselmouth.Sound([0.1] * 1000, sampling_frequency=1000).to_intensity(
                minimum_pitch=minimum_pitch
            )

        def get_total_duration(self) -> float:
            return 1.0

    voiced_info = VoicedFrameInfo(
        voiced_times=np.array([0.1, 0.2, 0.3]),
        voiced_mask=np.array([True, True, True]),
        total_frames=3,
    )

    monkeypatch.setattr(
        formants_module,
        "detect_vowel_segments",
        lambda *_args, **_kwargs: [],
    )

    extract_formants(_FakeSound(), voiced_info=voiced_info, mode="both", optimize_ceiling=False)

    assert call_count == 1


def test_compute_formant_dispersion_uses_regression_slope() -> None:
    dispersion = _compute_formant_dispersion_hz(
        f1=500.0,
        f2=1600.0,
        f3=2700.0,
        f4=3800.0,
    )

    assert dispersion == pytest.approx(1100.0)
    kept_dispersion, vtl_cm = _dispersion_and_vtl(dispersion)
    assert kept_dispersion == pytest.approx(1100.0)
    assert vtl_cm == pytest.approx(15.91, abs=0.01)


def test_compute_formant_dispersion_requires_three_formants() -> None:
    dispersion = _compute_formant_dispersion_hz(
        f1=500.0,
        f2=1600.0,
        f3=None,
        f4=None,
    )

    assert dispersion is None
    assert _dispersion_and_vtl(dispersion) == (None, None)


def test_compute_formant_dispersion_rejects_zero_slope() -> None:
    dispersion = _compute_formant_dispersion_hz(
        f1=500.0,
        f2=500.0,
        f3=500.0,
        f4=500.0,
    )

    assert dispersion is None


def test_compute_formant_dispersion_rejects_negative_slope() -> None:
    dispersion = _compute_formant_dispersion_hz(
        f1=3800.0,
        f2=2700.0,
        f3=1600.0,
        f4=500.0,
    )

    assert dispersion is None


def test_compute_formant_dispersion_allows_exactly_three_usable_formants() -> None:
    dispersion = _compute_formant_dispersion_hz(
        f1=500.0,
        f2=1600.0,
        f3=2700.0,
        f4=None,
    )

    assert dispersion == pytest.approx(1100.0)


def test_compute_formant_dispersion_ignores_zero_valued_formants() -> None:
    dispersion = _compute_formant_dispersion_hz(
        f1=0.0,
        f2=1600.0,
        f3=2700.0,
        f4=3800.0,
    )

    assert dispersion == pytest.approx(1100.0)


def test_implausible_vtl_discards_the_dispersion_with_it(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An implausible VTL must take its dispersion down with it: the result
    model requires the pair present-together-or-both-omitted, so keeping the
    dispersion alone raised at construction and errored the entire analysis
    (a real live-mic take died this way with job_not_complete)."""
    with caplog.at_level(logging.WARNING):
        dispersion, vtl_cm = _dispersion_and_vtl(0.1)

    assert dispersion is None
    assert vtl_cm is None
    assert "Discarding implausible VTL" in caplog.text


def test_whole_recording_formants_survive_implausible_dispersion(monkeypatch) -> None:
    """End-to-end guard: clustered formant medians (low regression slope →
    implausible VTL) must yield a valid analysis with the pair omitted, not a
    ValueError from WholeRecordingFormantAnalysis."""

    class _FakeFormant(_NarrowBandFormant):
        def get_value_at_time(self, formant_number: int, _t: float) -> float:
            # Nearly flat across formant indices: slope ≈ 33 Hz → VTL ≈ 530 cm.
            return 500.0 + 33.0 * formant_number

    class _FakeAnalysis:
        formant = _FakeFormant()
        formant_ceiling_hz = 5500.0

    voiced_info = VoicedFrameInfo(
        voiced_times=np.array([0.1, 0.2, 0.3]),
        voiced_mask=np.array([True, True, True]),
        total_frames=3,
    )

    result = extract_whole_recording_formants(voiced_info, analysis=_FakeAnalysis())

    assert result.formant_dispersion_hz is None
    assert result.vtl_cm is None
    assert result.num_voiced_frames == 3


def test_select_formant_ceiling_uses_pitch_guided_thresholds() -> None:
    assert select_formant_ceiling(None) == 5500.0
    assert select_formant_ceiling(0.0) == 5500.0
    assert select_formant_ceiling(120.0) == 5000.0
    assert select_formant_ceiling(150.0) == 5250.0
    assert select_formant_ceiling(160.0) == 5250.0
    assert select_formant_ceiling(180.0) == 5500.0
    assert select_formant_ceiling(210.0) == 5500.0


# --- Corridor ceiling optimization tests ---


def test_corridor_with_explicit_max_formant_bypasses_search(sine_200hz: parselmouth.Sound):
    _, voiced_info = extract_pitch(sine_200hz)
    result = extract_formants(
        sine_200hz, voiced_info=voiced_info, max_formant=5100.0, optimize_ceiling=True
    )
    assert result.formant_ceiling_hz == 5100.0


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


def test_corridor_whole_recording_stays_primary_source(sine_200hz: parselmouth.Sound):
    """When both modes are present, whole_recording remains the primary source."""
    _, voiced_info = extract_pitch(sine_200hz)
    result = extract_formants(
        sine_200hz, voiced_info=voiced_info, mode="both", optimize_ceiling=True
    )
    assert result.primary_source() == "whole-recording"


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

    The raw-Hz squared-diff cost (the pre-#432 behaviour) wrongly prefers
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

    monkeypatch.setattr("vocal_analyzer.engine.formant_analysis._score_formant_track", fake_score)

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

    monkeypatch.setattr("vocal_analyzer.engine.formant_analysis._score_formant_track", fake_score)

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

    monkeypatch.setattr("vocal_analyzer.engine.formant_analysis._score_formant_track", fake_score)

    selection = _select_formant_analysis_corridor(
        _FakeSound(),
        np.array([0.1, 0.2]),
        max_number_of_formants=7,
    )

    # The first candidate's Praat scoring failure was survived; a later
    # candidate still produced a winning selection. With descending cost the
    # coarse winner is the top ceiling (6500 Hz), and the refine pass then
    # scores its un-sampled lower neighbour (6250 Hz), which is cheaper still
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

    monkeypatch.setattr("vocal_analyzer.engine.formant_analysis._score_formant_track", fake_score)

    selection = _select_formant_analysis_corridor(
        _FakeSound(),
        np.array([0.1, 0.2]),
        max_number_of_formants=7,
    )

    assert selection is not None
    # With ascending cost the first surviving coarse candidate — the second
    # coarse point (5000 Hz, grid index 2; the first coarse point at 4500 Hz
    # raised) — is the lowest-cost survivor; refine neighbours score higher and
    # do not displace it.
    assert selection.formant_ceiling_hz == float(CORRIDOR_CEILINGS_HZ[CORRIDOR_COARSE_STRIDE])


def test_select_formant_ceiling_corridor_raises_when_all_candidates_fail():
    class _FakeSound:
        def to_formant_burg(self, **_kwargs):
            raise parselmouth.PraatError("boom")

    with pytest.raises(parselmouth.PraatError, match="Corridor ceiling search failed"):
        select_formant_ceiling_corridor(
            _FakeSound(),
            np.array([0.1, 0.2]),
        )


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
    # refine pass adds a single lower-neighbour evaluation on top of the coarse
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
    # coarse winner, so only the coarse pass plus one refine neighbour run —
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


def test_score_formant_track_returns_zero_for_empty_voiced_times():
    """Scoring with no voiced times returns zero cost."""

    class _FakeFormant(_NarrowBandFormant):
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            return 500.0

    assert _score_formant_track(_FakeFormant(), np.array([])).roughness == 0.0


def test_score_formant_track_with_partial_nan_values():
    """Partial NaN values accumulate penalty alongside valid-frame roughness cost."""
    from vocal_analyzer.engine.formant_analysis import FORMANT_TRACK_NAN_PENALTY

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


def test_prepare_formant_analysis_logs_and_reraises_praat_errors(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class _FakeSound:
        def to_formant_burg(self, **_kwargs):
            raise parselmouth.PraatError("burg exploded")

    with caplog.at_level(logging.WARNING), pytest.raises(parselmouth.PraatError):
        prepare_formant_analysis(_FakeSound(), pitch_median_hz=160.0)

    assert "Burg formant analysis failed at 5250 Hz ceiling." in caplog.text


# --- Coarse-to-fine corridor search invariants ---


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
                base = {1: 500.0, 2: 1500.0, 3: 2500.0}[formant_index]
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

    ceiling = select_formant_ceiling_corridor(sound, voiced_info.voiced_times)
    assert ceiling in CORRIDOR_CEILINGS_HZ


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
    """No ceiling is Burg-analysed/scored twice, and a successful search stays
    within the coarse pass plus a one-or-two-point refine (fewer than the
    exhaustive nine).

    The at-most-once invariant is structurally guaranteed on the success path
    (coarse indices are even, refine neighbours odd, so the sets are disjoint);
    the ``scored`` memo also serves as the rescue pass's visited-set so a total
    coarse failure never re-Burgs a ceiling either. This test locks the
    observable contract: unique evaluations, bounded count.
    """
    target = float(CORRIDOR_CEILINGS_HZ[3])  # forces an interior refine (two neighbours)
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
    # Coarse pass plus a bounded refine (one or two neighbours), never all nine.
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
                base = {1: 500.0, 2: 1500.0, 3: 2500.0}[formant_index]
                return base + (amplitude if self._call % 2 == 0 else -amplitude)

        return _Formant()


def test_coarse_to_fine_breaks_exact_ties_toward_the_lower_ceiling():
    """An exact score tie between the coarse winner and its lower refine
    neighbour resolves to the lower ceiling — matching the exhaustive sweep's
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
    """A refine neighbour that fails keeps the coarse winner instead of
    crashing or discarding the selection."""
    interior_winner = float(CORRIDOR_CEILINGS_HZ[4])  # 5500 Hz, both neighbours refine
    odd_ceilings = {float(c) for i, c in enumerate(CORRIDOR_CEILINGS_HZ) if i % 2}

    class _RefineFailingSound:
        def __init__(self) -> None:
            self.requested_ceilings: list[float] = []

        def to_formant_burg(self, **kwargs):
            ceiling = kwargs["maximum_formant"]
            self.requested_ceilings.append(ceiling)
            if ceiling in odd_ceilings:
                raise parselmouth.PraatError("refine neighbour blew up")
            amplitude = abs(ceiling - interior_winner)

            class _Formant(_NarrowBandFormant):
                def __init__(self) -> None:
                    self._call = 0

                def get_value_at_time(self, formant_index: int, _time: float) -> float:
                    self._call += 1
                    base = {1: 500.0, 2: 1500.0, 3: 2500.0}[formant_index]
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
    sweep's contract — and no ceiling is Burg-analysed twice."""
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
                    return {1: 500.0, 2: 1500.0, 3: 2500.0}[formant_index]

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


# --- Plausibility floor and identity-continuity cost ---


class _CeilingFormant:
    """Fake formant that only records the ceiling it was analysed at."""

    def __init__(self, ceiling: float) -> None:
        self.ceiling = ceiling


class _CeilingSound:
    """Fake sound whose Burg analyses carry their ceiling for a scored table."""

    def __init__(self) -> None:
        self.requested_ceilings: list[float] = []

    def to_formant_burg(self, **kwargs):
        ceiling = kwargs["maximum_formant"]
        self.requested_ceilings.append(ceiling)
        return _CeilingFormant(ceiling)


def _search_scored_table(
    monkeypatch: pytest.MonkeyPatch,
    table: dict[int, tuple[float, tuple[float, float, float]]],
    bandwidths: dict[int, tuple[float, float, float]] | None = None,
):
    """Run the corridor search with each ceiling's (roughness, medians) from *table*.

    F1-F3 bandwidths come from *bandwidths* and are a narrow 100 Hz for any
    ceiling it leaves out.
    """

    def fake_score(formant: _CeilingFormant, _voiced_times) -> _TrackScore:
        ceiling = int(formant.ceiling)
        roughness, medians = table[ceiling]
        widths = (bandwidths or {}).get(ceiling, (100.0, 100.0, 100.0))
        return _TrackScore(roughness=roughness, medians=medians, bandwidths=widths)

    monkeypatch.setattr("vocal_analyzer.engine.formant_analysis._score_formant_track", fake_score)
    sound = _CeilingSound()
    selection = _select_formant_analysis_corridor(
        sound,
        np.linspace(0.1, 1.0, 10),
        max_number_of_formants=5,
    )
    return selection, sound


# ``spaa-male-u`` per-ceiling roughness and F1-F3 medians measured in #476.
# 4750, 5500 and 6000 Hz were not in that table; they carry values between
# their measured neighbours.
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


def test_corridor_rejects_the_476_lost_f2_winner(monkeypatch: pytest.MonkeyPatch):
    """The #476 table's smoothest ceilings lost F2; the search must not pick them."""
    selection, _ = _search_scored_table(monkeypatch, _SPAA_MALE_U_TABLE)

    assert selection is not None
    assert selection.formant_ceiling_hz == 5250.0
    assert _SPAA_MALE_U_TABLE[5250][1][1] < 1000.0
    # 6500 Hz (coarse) was scored and excluded.
    assert selection.plausible == selection.evaluated - 1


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
                        return {1: 500.0, 2: 14050.9, 3: 15000.0}[formant_index]
                    if formant_index == 2 and frame == 1:
                        return float("nan")
                    return {1: 500.0, 2: 1500.0, 3: 2500.0}[formant_index]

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


# 110/1150/i klattwerk sketch from #749 (targets F1-F3 427/2713/3331 Hz):
# per-ceiling roughness, F1-F3 medians and F1-F3 median bandwidths, rounded.
# Below 5250 Hz a broad surplus pole sits in the F2 slot; 5250 and 5500 Hz
# fail the F3-F2 spacing floor.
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


def test_corridor_rejects_a_smoother_track_with_a_surplus_pole(monkeypatch: pytest.MonkeyPatch):
    """#749: a ceiling too low for five resonances loses despite smoother tracks.

    4500 Hz is the smoothest plausible ceiling, but its F2 slot holds a 945 Hz
    wide surplus pole and F2 reads 1797 Hz against a 2713 Hz target. 5750 and
    6000 Hz tie on roughness with narrow bandwidths, and the tie goes to the
    lower ceiling.
    """
    selection, _ = _search_scored_table(
        monkeypatch, _LOW_F0_FRONT_TABLE, _LOW_F0_FRONT_BANDWIDTHS
    )

    assert selection is not None
    assert selection.formant_ceiling_hz == 5750.0
    assert selection.bandwidth == 0.0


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


def test_score_formant_track_takes_bandwidth_median_over_defined_frames():
    """A frame where the formant is undefined does not contribute its bandwidth."""

    class _Formant:
        def get_value_at_time(self, formant_index: int, time: float) -> float:
            return float("nan") if time == 0.2 else 500.0 * formant_index

        def get_bandwidth_at_time(self, formant_index: int, time: float) -> float:
            return {0.1: 80.0, 0.2: 5000.0, 0.3: 120.0}[time] * formant_index

    track = _score_formant_track(_Formant(), np.array([0.1, 0.2, 0.3]))

    assert track.bandwidths == (100.0, 200.0, 300.0)


def test_floor_and_identity_keep_the_burg_evaluation_budget(monkeypatch: pytest.MonkeyPatch):
    """The coarse pass plus at most two refine neighbours, each at most once."""
    selection, sound = _search_scored_table(monkeypatch, _SPAA_MALE_U_TABLE)

    assert selection is not None
    assert len(sound.requested_ceilings) == len(set(sound.requested_ceilings))
    assert len(sound.requested_ceilings) <= _COARSE_CANDIDATE_COUNT + 2
    assert selection.evaluated == len(sound.requested_ceilings)


def test_per_vowel_ceiling_roundtrip_guards_segment_readings(caplog):
    from vocal_analyzer.engine.vowel_formants import extract_segment_formants
    from vocal_analyzer.models.results import FormantResult
    from vocal_analyzer.models.transcription import TranscriptSegment

    class FakeFormant(_NarrowBandFormant):
        def get_value_at_time(self, index, time):
            return {1: 500.0, 2: 1500.0, 3: 7000.0}[index]

    sound = parselmouth.Sound(np.sin(2 * np.pi * 100 * np.arange(16000) / 16000), 16000)
    times = np.arange(0.1, 0.9, 0.01)
    info = VoicedFrameInfo(times, np.ones(len(times), dtype=bool), len(times))
    analysis = formants_module.PreparedFormantAnalysis(FakeFormant(), 5000.0)
    result = formants_module.extract_formants(
        sound,
        info,
        mode="per_vowel",
        analysis=analysis,
        aligned_vowel_segments=[AlignedVowelSegment("AA", 0.2, 0.8, "open")],
    )
    assert result.per_vowel is not None
    assert result.formant_ceiling_hz == 5000
    assert FormantResult.from_dict(result.to_dict()).formant_ceiling_hz == 5000
    assert result.formant_dispersion_hz is None  # Whole-recording-only evidence.
    rows = extract_segment_formants(
        sound,
        [TranscriptSegment(text="a", start=0.2, end=0.8)],
        times,
        formant_obj=analysis.formant,
        ceiling_hz=result.formant_ceiling_hz,
    )
    assert rows[0].f3_median is None
    assert "out-of-band" in caplog.text
