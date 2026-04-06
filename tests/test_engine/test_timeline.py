"""Tests for timeline data extraction."""

from types import SimpleNamespace

import numpy as np
import parselmouth
import pytest

import vocal_analyzer.engine.timeline as timeline_module
from vocal_analyzer.engine.timeline import extract_timeline
from vocal_analyzer.models.timeline import TimelineData, WordSegment


def _make_sound(duration: float = 3.0, freq: float = 200.0, sr: int = 44100) -> parselmouth.Sound:
    """Create a synthetic pitched sound."""
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = np.sin(2 * np.pi * freq * t)
    return parselmouth.Sound(samples, sampling_frequency=sr)


def test_extract_timeline_returns_timeline_data():
    sound = _make_sound()
    result = extract_timeline(sound)
    assert isinstance(result, TimelineData)
    assert result.duration > 0


def test_pitch_contour_has_entries():
    sound = _make_sound()
    result = extract_timeline(sound)
    assert len(result.pitch_contour) > 0
    # Each entry is (time, f0_or_none)
    for t, f0 in result.pitch_contour:
        assert isinstance(t, float)
        assert f0 is None or isinstance(f0, float)


def test_formant_tracks_has_entries():
    sound = _make_sound()
    result = extract_timeline(sound)
    assert len(result.formant_tracks) > 0
    for entry in result.formant_tracks:
        assert isinstance(entry[0], float)


def test_intensity_contour_has_entries():
    sound = _make_sound()
    result = extract_timeline(sound)
    assert len(result.intensity_contour) > 0
    for t, db in result.intensity_contour:
        assert isinstance(t, float)
        assert isinstance(db, float)


def test_waveform_is_downsampled():
    sound = _make_sound(duration=10.0)
    result = extract_timeline(sound)
    # Should be roughly 4000 points regardless of input length
    assert len(result.waveform_samples) <= 5000
    assert len(result.waveform_samples) > 100
    assert result.waveform_sample_rate > 0


def test_waveform_short_audio():
    """Short audio shouldn't be downsampled beyond its length."""
    sound = _make_sound(duration=1.0, sr=8000)  # 8000 samples
    result = extract_timeline(sound)
    assert len(result.waveform_samples) <= 8000


def test_word_segments_default_empty():
    sound = _make_sound()
    result = extract_timeline(sound)
    assert result.word_segments == []


def test_timeline_data_round_trip():
    data = TimelineData(
        duration=3.0,
        pitch_contour=[(0.1, 200.0), (0.2, None), (0.3, 210.5)],
        formant_tracks=[(0.1, 500.0, 1500.0, 2800.0)],
        intensity_contour=[(0.1, 70.0), (0.2, 65.0)],
        waveform_samples=[0.1, 0.5, -0.3],
        waveform_sample_rate=100.0,
        word_segments=[WordSegment(text="hello", start=0.1, end=0.5)],
    )
    restored = TimelineData.from_dict(data.to_dict())
    assert restored.duration == 3.0
    assert len(restored.pitch_contour) == 3
    assert restored.pitch_contour[1][1] is None
    assert len(restored.word_segments) == 1
    assert restored.word_segments[0].text == "hello"


def test_word_segment_round_trip():
    seg = WordSegment(text="world", start=1.0, end=1.5)
    restored = WordSegment.from_dict(seg.to_dict())
    assert restored.text == "world"
    assert restored.start == 1.0
    assert restored.end == 1.5


def test_extract_timeline_disables_corridor_without_voiced_times(
    monkeypatch: pytest.MonkeyPatch,
):
    calls: list[dict[str, object]] = []

    class _FakeFormant:
        n_frames = 1

        def get_time_from_frame_number(self, _frame_number: int) -> float:
            return 0.1

        def get_value_at_time(self, _formant_index: int, _time: float) -> float:
            return 500.0

    def fake_prepare_formant_analysis(*_args, **kwargs):
        calls.append(kwargs)
        return SimpleNamespace(formant=_FakeFormant())

    monkeypatch.setattr(
        timeline_module,
        "prepare_formant_analysis",
        fake_prepare_formant_analysis,
    )

    result = extract_timeline(_make_sound())

    assert result.formant_tracks
    assert calls[0]["optimize_ceiling"] is False
