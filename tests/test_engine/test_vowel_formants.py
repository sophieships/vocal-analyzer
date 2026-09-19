"""Tests for per-segment vowel formant extraction."""

import logging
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


def _dense_voiced_times(duration: float = 3.0, step: float = 0.005) -> np.ndarray:
    """Synthetic dense voicing array for tests that don't care about gating.

    Tests that exercise formant extraction on synthetic continuous tones
    need a voiced_times array dense enough that every sampled timestamp
    falls within tolerance. A 5 ms step is half the default 10 ms pitch
    frame and well under the 20 ms voicing tolerance, so every formant
    sample is treated as voiced.
    """
    return np.arange(0.0, duration + step, step)


def test_extract_segment_formants_returns_results():
    sound = _make_sound()
    segments = [
        TranscriptSegment(text="hello", start=0.5, end=1.5),
        TranscriptSegment(text="world", start=1.6, end=2.5),
    ]
    results = extract_segment_formants(sound, segments, _dense_voiced_times())
    assert len(results) > 0
    for vf in results:
        assert vf.num_frames > 0


def test_extract_segment_formants_empty_segments():
    sound = _make_sound()
    results = extract_segment_formants(sound, [], _dense_voiced_times())
    assert results == []


def test_extract_segment_formants_preserves_segment_text():
    sound = _make_sound()
    segments = [TranscriptSegment(text="test", start=0.5, end=1.5)]
    results = extract_segment_formants(sound, segments, _dense_voiced_times())
    assert len(results) == 1
    assert results[0].segment.text == "test"
    assert results[0].segment.start == 0.5
    assert results[0].segment.end == 1.5


def test_extract_segment_formants_out_of_bounds():
    """Segments outside audio range should be skipped (no frames)."""
    sound = _make_sound(duration=2.0)
    segments = [TranscriptSegment(text="beyond", start=10.0, end=11.0)]
    results = extract_segment_formants(sound, segments, _dense_voiced_times(duration=2.0))
    # Formant extraction beyond audio bounds yields NaN -> no frames -> skipped
    assert len(results) == 0


def test_extract_segment_formants_multiple_words():
    sound = _make_sound(duration=3.0)
    segments = [
        TranscriptSegment(text="a", start=0.2, end=0.5),
        TranscriptSegment(text="b", start=0.6, end=1.0),
        TranscriptSegment(text="c", start=1.1, end=1.5),
    ]
    results = extract_segment_formants(sound, segments, _dense_voiced_times())
    assert len(results) >= 1  # At least some words should have formant data
    texts = [vf.segment.text for vf in results]
    # The in-range segments should all produce results
    for seg_text in ["a", "b", "c"]:
        assert seg_text in texts


def test_formant_values_are_positive():
    sound = _make_sound()
    segments = [TranscriptSegment(text="word", start=0.5, end=1.5)]
    results = extract_segment_formants(sound, segments, _dense_voiced_times())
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

    results = extract_segment_formants(sound, segments, _dense_voiced_times())

    # Zero/negative duration segments fall through the seg.end <= seg.start
    # guard before any sample loop runs, so they are dropped entirely (not
    # placeholders — those are reserved for "we tried and found nothing").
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
        sampling_frequency = 16000

        def to_formant_burg(self, **_kwargs):
            return _FakeFormant()

        def get_total_duration(self) -> float:
            return 1.0

    segments = [TranscriptSegment(text="word", start=0.1, end=0.2)]

    results = extract_segment_formants(
        _FakeSound(),
        segments,
        np.array([0.1, 0.15, 0.2]),
        time_step=0.2,
    )

    assert len(results) == 1
    assert results[0].f1_median == 500.0
    assert results[0].f2_median is None
    assert results[0].f3_median is None


def test_extract_segment_formants_disables_ceiling_optimization(
    monkeypatch: pytest.MonkeyPatch,
):
    """Per-segment extraction reuses the corridor result rather than
    re-optimizing per word, which would be both expensive and noisy."""
    calls: list[dict[str, object]] = []

    class _FakeFormant:
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            return {1: 500.0, 2: 1500.0, 3: 2500.0}[formant_index]

    def fake_prepare_formant_analysis(*_args, **kwargs):
        calls.append(kwargs)
        return SimpleNamespace(formant=_FakeFormant(), formant_ceiling_hz=5500.0)

    monkeypatch.setattr(
        vowel_formants_module,
        "prepare_formant_analysis",
        fake_prepare_formant_analysis,
    )

    sound = _make_sound()
    segments = [TranscriptSegment(text="word", start=0.5, end=1.5)]
    results = extract_segment_formants(sound, segments, _dense_voiced_times())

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
        sampling_frequency = 16000

        def get_total_duration(self) -> float:
            return 1.0

    segments = [TranscriptSegment(text="word", start=0.1, end=0.3)]
    voiced_times = np.array([0.1, 0.11, 0.12])

    results = extract_segment_formants(
        _FakeSound(),
        segments,
        voiced_times,
        formant_obj=_FakeFormant(),
        time_step=0.05,
    )

    assert len(results) == 1
    assert results[0].f1_median == 500.0
    assert results[0].f2_median == 1500.0
    assert results[0].f3_median == 2500.0
    assert results[0].num_frames == 1


def test_extract_segment_formants_drops_out_of_band_f3_with_ceiling() -> None:
    """An external Burg object's out-of-band F3 is discarded when its ceiling
    is supplied, and survives when it is not (the pre-#421 behaviour).

    This is the path the web runtime uses (reusing the whole-recording Burg
    object), so the ceiling must be threaded in for the guard to apply.
    """

    class _FakeFormant:
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            return {1: 500.0, 2: 1500.0, 3: 14050.9}[formant_index]

    class _FakeSound:
        sampling_frequency = 16000

        def get_total_duration(self) -> float:
            return 1.0

    segments = [TranscriptSegment(text="word", start=0.1, end=0.3)]
    voiced_times = np.array([0.1, 0.11, 0.12])

    guarded = extract_segment_formants(
        _FakeSound(),
        segments,
        voiced_times,
        formant_obj=_FakeFormant(),
        time_step=0.05,
        ceiling_hz=6500.0,
    )
    assert len(guarded) == 1
    assert guarded[0].f1_median == 500.0
    assert guarded[0].f3_median is None

    unguarded = extract_segment_formants(
        _FakeSound(),
        segments,
        voiced_times,
        formant_obj=_FakeFormant(),
        time_step=0.05,
    )
    assert unguarded[0].f3_median == 14050.9


def test_extract_segment_formants_warns_on_out_of_band(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """This path runs standalone (transcribe CLI, per-vowel-only mode) where the
    whole-recording sentinel does not, so it must warn on its own drops (#421)."""

    class _FakeFormant:
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            return {1: 500.0, 2: 1500.0, 3: 14050.9}[formant_index]

    class _FakeSound:
        sampling_frequency = 16000

        def get_total_duration(self) -> float:
            return 1.0

    segments = [TranscriptSegment(text="word", start=0.1, end=0.3)]
    voiced_times = np.array([0.1, 0.11, 0.12])

    logger_name = "vocal_analyzer.engine.vowel_formants"
    with caplog.at_level(logging.WARNING, logger=logger_name):
        extract_segment_formants(
            _FakeSound(),
            segments,
            voiced_times,
            formant_obj=_FakeFormant(),
            time_step=0.05,
            ceiling_hz=6500.0,
        )
    assert "out-of-band" in caplog.text

    caplog.clear()
    with caplog.at_level(logging.WARNING, logger=logger_name):
        extract_segment_formants(
            _FakeSound(),
            segments,
            voiced_times,
            formant_obj=_FakeFormant(),
            time_step=0.05,
        )
    assert "out-of-band" not in caplog.text


def test_extract_segment_formants_emits_placeholder_for_fully_unvoiced_segments() -> None:
    """Per #84: when every sample in a transcript segment is gated out
    by voicing, emit a placeholder VowelFormant with all-None medians
    and num_frames=0, instead of silently dropping the segment.

    The disagreement between Whisper ("there is a word here") and the
    pitch tracker ("there are no voiced frames in this window") is real
    and worth surfacing. Pre-#84 the segment vanished from the per-word
    table with no explanation; debuggers couldn't tell whether the
    gating logic, the pitch floor, or Whisper hallucination was the
    cause. Do NOT "fix" this test by restoring the silent-drop behaviour.
    """

    class _FakeFormant:
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            return {1: 500.0, 2: 1500.0, 3: 2500.0}[formant_index]

    class _FakeSound:
        sampling_frequency = 16000

        def get_total_duration(self) -> float:
            return 1.0

    segments = [TranscriptSegment(text="word", start=0.1, end=0.3)]

    results = extract_segment_formants(
        _FakeSound(),
        segments,
        np.array([0.6, 0.7]),
        formant_obj=_FakeFormant(),
        time_step=0.05,
    )

    assert len(results) == 1
    placeholder = results[0]
    assert placeholder.segment.text == "word"
    assert placeholder.segment.start == 0.1
    assert placeholder.segment.end == 0.3
    assert placeholder.num_frames == 0
    assert placeholder.f1_median is None
    assert placeholder.f2_median is None
    assert placeholder.f3_median is None


def test_extract_segment_formants_raises_on_none_voiced_times() -> None:
    """Rehydration landmine guard from issue #83.

    AnalysisResult.voiced_times is intentionally not serialized, so a
    rehydrated result has voiced_times=None. Forwarding that None to
    extract_segment_formants would silently disable gating, so the raise
    here is the loud failure that catches any caller making that mistake.
    """
    with pytest.raises(TypeError, match="voiced_times is required"):
        extract_segment_formants(
            _make_sound(),
            [TranscriptSegment(text="word", start=0.1, end=0.2)],
            None,  # type: ignore[arg-type]
        )


def test_extract_segment_formants_rejects_2d_voiced_times() -> None:
    with pytest.raises(ValueError, match="must be 1-D"):
        extract_segment_formants(
            _make_sound(),
            [TranscriptSegment(text="word", start=0.1, end=0.2)],
            np.array([[0.1, 0.2], [0.3, 0.4]]),
        )


def test_extract_segment_formants_rejects_unsorted_voiced_times() -> None:
    with pytest.raises(ValueError, match="sorted ascending"):
        extract_segment_formants(
            _make_sound(),
            [TranscriptSegment(text="word", start=0.1, end=0.2)],
            np.array([0.3, 0.1, 0.2]),
        )
