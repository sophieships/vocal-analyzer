"""Tests for per-segment vowel formant extraction."""

import math
from types import SimpleNamespace

import numpy as np
import parselmouth
import pytest

import vocal_analyzer.engine.vowel_formants as vowel_formants_module
from vocal_analyzer.engine.vowel_formants import extract_segment_formants
from vocal_analyzer.models.transcription import TranscriptSegment


def _make_sound(duration: float = 3.0, sr: int = 44100) -> parselmouth.Sound:
    """Create a synthetic sound with harmonic content for formant extraction."""
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    # Combine harmonics to produce formant-like content
    samples = (
        np.sin(2 * np.pi * 200 * t)
        + 0.5 * np.sin(2 * np.pi * 400 * t)
        + 0.3 * np.sin(2 * np.pi * 800 * t)
    )
    return parselmouth.Sound(samples, sampling_frequency=sr)


def test_extract_segment_formants_returns_results():
    sound = _make_sound()
    segments = [
        TranscriptSegment(text="hello", start=0.5, end=1.5),
        TranscriptSegment(text="world", start=1.6, end=2.5),
    ]
    results = extract_segment_formants(sound, segments)
    assert len(results) > 0
    for vf in results:
        assert vf.num_frames > 0


def test_extract_segment_formants_empty_segments():
    sound = _make_sound()
    results = extract_segment_formants(sound, [])
    assert results == []


def test_extract_segment_formants_preserves_segment_text():
    sound = _make_sound()
    segments = [TranscriptSegment(text="test", start=0.5, end=1.5)]
    results = extract_segment_formants(sound, segments)
    assert len(results) == 1
    assert results[0].segment.text == "test"
    assert results[0].segment.start == 0.5
    assert results[0].segment.end == 1.5


def test_extract_segment_formants_out_of_bounds():
    """Segments outside audio range should be skipped (no frames)."""
    sound = _make_sound(duration=2.0)
    segments = [TranscriptSegment(text="beyond", start=10.0, end=11.0)]
    results = extract_segment_formants(sound, segments)
    # Formant extraction beyond audio bounds yields NaN -> no frames -> skipped
    assert len(results) == 0


def test_extract_segment_formants_multiple_words():
    sound = _make_sound(duration=3.0)
    segments = [
        TranscriptSegment(text="a", start=0.2, end=0.5),
        TranscriptSegment(text="b", start=0.6, end=1.0),
        TranscriptSegment(text="c", start=1.1, end=1.5),
    ]
    results = extract_segment_formants(sound, segments)
    assert len(results) >= 1  # At least some words should have formant data
    texts = [vf.segment.text for vf in results]
    # The in-range segments should all produce results
    for seg_text in ["a", "b", "c"]:
        assert seg_text in texts


def test_formant_values_are_positive():
    sound = _make_sound()
    segments = [TranscriptSegment(text="word", start=0.5, end=1.5)]
    results = extract_segment_formants(sound, segments)
    assert len(results) == 1
    vf = results[0]
    # At least F1 and F2 should be positive for a harmonic sound
    assert vf.f1_median > 0
    assert vf.f2_median > 0


def test_extract_segment_formants_skips_zero_or_negative_duration_segments():
    sound = _make_sound()
    segments = [
        TranscriptSegment(text="flat", start=0.5, end=0.5),
        TranscriptSegment(text="backwards", start=1.0, end=0.8),
    ]

    results = extract_segment_formants(sound, segments)

    assert results == []


def test_extract_segment_formants_uses_none_for_missing_formants():
    class _FakeFormant:
        n_frames = 1

        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            values = {
                1: 500.0,
                2: math.nan,
                3: math.nan,
            }
            return values[formant_index]

    class _FakeSound:
        def to_formant_burg(self, **_kwargs):
            return _FakeFormant()

        def get_total_duration(self) -> float:
            return 1.0

    segments = [TranscriptSegment(text="word", start=0.1, end=0.2)]

    results = extract_segment_formants(_FakeSound(), segments, time_step=0.2)

    assert len(results) == 1
    assert results[0].f1_median == 500.0
    assert results[0].f2_median is None
    assert results[0].f3_median is None


def test_extract_segment_formants_disables_corridor_without_voiced_times(
    monkeypatch: pytest.MonkeyPatch,
):
    calls: list[dict[str, object]] = []

    class _FakeFormant:
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            return {1: 500.0, 2: 1500.0, 3: 2500.0}[formant_index]

    def fake_prepare_formant_analysis(*_args, **kwargs):
        calls.append(kwargs)
        return SimpleNamespace(formant=_FakeFormant())

    monkeypatch.setattr(
        vowel_formants_module,
        "prepare_formant_analysis",
        fake_prepare_formant_analysis,
    )

    sound = _make_sound()
    segments = [TranscriptSegment(text="word", start=0.5, end=1.5)]
    results = extract_segment_formants(sound, segments)

    assert len(results) == 1
    assert calls[0]["optimize_ceiling"] is False


def test_extract_segment_formants_gates_samples_to_voiced_times() -> None:
    class _FakeFormant:
        def get_value_at_time(self, formant_index: int, time_s: float) -> float:
            if time_s < 0.2:
                values = {1: 500.0, 2: 1500.0, 3: 2500.0}
            else:
                values = {1: 900.0, 2: 1900.0, 3: 2900.0}
            return values[formant_index]

    class _FakeSound:
        def get_total_duration(self) -> float:
            return 1.0

    segments = [TranscriptSegment(text="word", start=0.1, end=0.3)]
    voiced_times = np.array([0.1, 0.11, 0.12])

    results = extract_segment_formants(
        _FakeSound(),
        segments,
        formant_obj=_FakeFormant(),
        time_step=0.05,
        voiced_times=voiced_times,
    )

    assert len(results) == 1
    assert results[0].f1_median == 500.0
    assert results[0].f2_median == 1500.0
    assert results[0].f3_median == 2500.0
    assert results[0].num_frames == 1


def test_extract_segment_formants_skips_fully_unvoiced_segments() -> None:
    class _FakeFormant:
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            return {1: 500.0, 2: 1500.0, 3: 2500.0}[formant_index]

    class _FakeSound:
        def get_total_duration(self) -> float:
            return 1.0

    segments = [TranscriptSegment(text="word", start=0.1, end=0.3)]

    results = extract_segment_formants(
        _FakeSound(),
        segments,
        formant_obj=_FakeFormant(),
        time_step=0.05,
        voiced_times=np.array([0.6, 0.7]),
    )

    assert results == []
