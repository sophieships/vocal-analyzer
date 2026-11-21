"""Tests for formant extraction."""

import logging

import numpy as np
import parselmouth
import pytest

from tests.test_engine.formant_helpers import (
    _ConstantFormant,
    _NarrowBandFormant,
)
from vocal_analyzer.engine import formants as formants_module
from vocal_analyzer.engine.formant_analysis import (
    PreparedFormantAnalysis,
    is_formant_within_ceiling,
    select_formant_ceiling,
)
from vocal_analyzer.engine.formants import (
    _compute_formant_dispersion_hz,
    _dispersion_and_vtl,
    extract_formants,
    extract_whole_recording_formants,
)
from vocal_analyzer.engine.pitch import VoicedFrameInfo, extract_pitch
from vocal_analyzer.models.timeline import AlignedVowelSegment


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


def test_corridor_whole_recording_stays_primary_source(sine_200hz: parselmouth.Sound):
    """When both modes are present, whole_recording remains the primary source."""
    _, voiced_info = extract_pitch(sine_200hz)
    result = extract_formants(
        sine_200hz, voiced_info=voiced_info, mode="both", optimize_ceiling=True
    )
    assert result.whole_recording is not None
    assert result.per_vowel is not None
    assert result.f1_median == result.whole_recording.f1_median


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
