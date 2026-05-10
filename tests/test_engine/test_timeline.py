"""Tests for timeline data extraction."""

from types import SimpleNamespace

import numpy as np
import parselmouth
import pytest

import vocal_analyzer.engine.timeline as timeline_module
from vocal_analyzer.engine.pitch import PitchFrameTrack
from vocal_analyzer.engine.timeline import (
    _extract_formant_tracks,
    extract_timeline,
    extract_timeline_from_workspace,
)
from vocal_analyzer.models.timeline import (
    AlignedVowelSegment,
    AlignmentData,
    PhoneSegment,
    SegmentLayerStatus,
    TimelineData,
    WordSegment,
)


def _make_sound(duration: float = 3.0, freq: float = 200.0, sr: int = 44100) -> parselmouth.Sound:
    """Create a synthetic pitched sound."""
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = np.sin(2 * np.pi * freq * t)
    return parselmouth.Sound(samples, sampling_frequency=sr)


def _make_voiced_silence_voiced_sound(
    sr: int = 16_000,
    voiced_duration: float = 1.0,
    silence_duration: float = 1.0,
    freq: float = 180.0,
) -> parselmouth.Sound:
    """Create a voiced-silence-voiced signal for voicing-gap regression tests."""
    voiced_t = np.linspace(0, voiced_duration, int(sr * voiced_duration), endpoint=False)
    silence_t = np.linspace(0, silence_duration, int(sr * silence_duration), endpoint=False)
    voiced = 0.3 * np.sin(2 * np.pi * freq * voiced_t)
    silence = np.zeros_like(silence_t)
    samples = np.concatenate((voiced, silence, voiced))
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
        phone_segments=[
            PhoneSegment(label="HH", start=0.1, end=0.2, word_text="hello")
        ],
        vowel_segments=[
            AlignedVowelSegment(
                label="EH",
                start=0.2,
                end=0.35,
                word_text="hello",
                vowel_class="mid-front",
            )
        ],
    )
    restored = TimelineData.from_dict(data.to_dict())
    assert restored.duration == 3.0
    assert len(restored.pitch_contour) == 3
    assert restored.pitch_contour[1][1] is None
    assert len(restored.word_segments) == 1
    assert restored.word_segments[0].text == "hello"
    assert restored.phone_segments[0].label == "HH"
    assert restored.vowel_segments[0].vowel_class == "mid-front"


def test_word_segment_round_trip():
    seg = WordSegment(text="world", start=1.0, end=1.5)
    restored = WordSegment.from_dict(seg.to_dict())
    assert restored.text == "world"
    assert restored.start == 1.0
    assert restored.end == 1.5


def test_phone_segment_round_trip():
    seg = PhoneSegment(label="S", start=0.1, end=0.2, word_text="sip")
    restored = PhoneSegment.from_dict(seg.to_dict())
    assert restored == seg


def test_aligned_vowel_segment_round_trip():
    seg = AlignedVowelSegment(
        label="IH",
        start=0.2,
        end=0.35,
        word_text="sip",
        vowel_class="close-front",
    )
    restored = AlignedVowelSegment.from_dict(seg.to_dict())
    assert restored == seg


def test_alignment_data_round_trip():
    data = AlignmentData(
        backend_name="transcript",
        requested_backend="mfa",
        language="en",
        word_status=SegmentLayerStatus(state="available", reason="transcript_segments"),
        phone_status=SegmentLayerStatus(
            state="unavailable",
            reason="phone_model_unavailable",
            message="Phone model unavailable.",
        ),
        vowel_status=SegmentLayerStatus(
            state="unavailable",
            reason="phone_model_unavailable",
            message="Vowel model unavailable.",
        ),
        word_segments=[WordSegment(text="sip", start=0.1, end=0.4)],
        phone_segments=[PhoneSegment(label="S", start=0.1, end=0.2)],
        vowel_segments=[AlignedVowelSegment(label="IH", start=0.2, end=0.3)],
    )

    restored = AlignmentData.from_dict(data.to_dict())

    assert restored == data


def test_alignment_data_rejects_available_empty_layer():
    with pytest.raises(ValueError, match="word_status is available"):
        AlignmentData(
            backend_name="transcript",
            requested_backend="transcript",
            language="en",
            word_status=SegmentLayerStatus(
                state="available", reason="transcript_segments"
            ),
            phone_status=SegmentLayerStatus(
                state="unavailable", reason="phone_model_unavailable"
            ),
            vowel_status=SegmentLayerStatus(
                state="unavailable", reason="phone_model_unavailable"
            ),
        )


def test_timeline_data_from_dict_backcompat_missing_word_segments():
    """A timeline payload from before word_segments was added must
    rehydrate cleanly with an empty word_segments list, not raise.
    Locks in the backward-compat default in TimelineData.from_dict so
    a future refactor can't drop the .get() fallback."""
    legacy_payload = {
        "duration": 2.0,
        "pitch_contour": [[0.1, 200.0], [0.2, None]],
        "formant_tracks": [[0.1, 500.0, 1500.0, 2800.0]],
        "intensity_contour": [[0.1, 70.0]],
        "waveform_samples": [0.1, -0.2],
        "waveform_sample_rate": 100.0,
        # Note: no "word_segments" key — represents a stored timeline
        # payload from before that field existed.
    }

    restored = TimelineData.from_dict(legacy_payload)

    assert restored.duration == 2.0
    assert restored.word_segments == []
    assert restored.phone_segments == []
    assert restored.vowel_segments == []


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


def test_extract_timeline_consumes_precomputed_pitch_and_formants(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _PreparedFormant:
        n_frames = 1

        def get_time_from_frame_number(self, _frame_number: int) -> float:
            return 0.1

        def get_value_at_time(self, _formant_index: int, _time: float) -> float:
            return 500.0

    def fail_prepare_formant_analysis(*_args, **_kwargs):
        raise AssertionError("prepare_formant_analysis should not be called")

    monkeypatch.setattr(
        timeline_module,
        "prepare_formant_analysis",
        fail_prepare_formant_analysis,
    )
    workspace = SimpleNamespace(
        sound=_make_sound(),
        effective_pitch_floor_hz=75.0,
        effective_pitch_ceiling_hz=600.0,
        selected_formant_ceiling_hz=5500.0,
        pitch_result=SimpleNamespace(median=200.0),
        pitch_frame_track=PitchFrameTrack(
            frequencies_hz=np.array([200.0, 0.0]),
            times_s=np.array([0.1, 0.2]),
            effective_floor_hz=75.0,
            effective_ceiling_hz=600.0,
        ),
        voiced_info=SimpleNamespace(voiced_times=np.array([0.1])),
        formant_analysis=SimpleNamespace(formant=_PreparedFormant()),
    )

    result = extract_timeline_from_workspace(workspace)

    assert result.pitch_contour[:2] == [(0.1, 200.0), (0.2, None)]
    assert result.formant_tracks == [(0.1, 500.0, 500.0, 500.0)]


def test_extract_timeline_from_workspace_handles_missing_formant_analysis() -> None:
    """Low-sample-rate workspaces leave formant_analysis None; helper must cope."""
    workspace = SimpleNamespace(
        sound=_make_sound(),
        effective_pitch_floor_hz=75.0,
        effective_pitch_ceiling_hz=600.0,
        selected_formant_ceiling_hz=None,
        pitch_result=SimpleNamespace(median=200.0),
        pitch_frame_track=PitchFrameTrack(
            frequencies_hz=np.array([200.0, 0.0]),
            times_s=np.array([0.1, 0.2]),
            effective_floor_hz=75.0,
            effective_ceiling_hz=600.0,
        ),
        voiced_info=SimpleNamespace(voiced_times=np.array([0.1])),
        formant_analysis=None,
    )

    result = extract_timeline_from_workspace(workspace)

    assert result.pitch_contour[:2] == [(0.1, 200.0), (0.2, None)]
    # When formant_analysis is None the helper must fall back to
    # building a Praat formant from the sound rather than dereferencing
    # workspace.formant_analysis.formant unconditionally.
    assert result.formant_tracks


def test_extract_timeline_gates_formants_to_voiced_regions() -> None:
    result = extract_timeline(_make_voiced_silence_voiced_sound())

    middle_formants = [
        (time_s, f1, f2, f3)
        for time_s, f1, f2, f3 in result.formant_tracks
        if 1.05 <= time_s <= 1.95
    ]
    assert middle_formants
    assert all(f1 is None and f2 is None and f3 is None for _, f1, f2, f3 in middle_formants)

    leading_pitch = [
        f0 for time_s, f0 in result.pitch_contour
        if 0.2 <= time_s <= 0.8 and f0 is not None
    ]
    trailing_pitch = [
        f0 for time_s, f0 in result.pitch_contour
        if 2.2 <= time_s <= 2.8 and f0 is not None
    ]
    assert leading_pitch
    assert trailing_pitch

    # Pitch contour should also reflect the silent middle; otherwise a
    # regression where the voicing detector leaks into silence would be
    # invisible to the formant-only assertions above.
    middle_pitch = [
        f0 for time_s, f0 in result.pitch_contour
        if 1.05 <= time_s <= 1.95 and f0 is not None
    ]
    assert not middle_pitch


class _FakeFormant:
    """Minimal stand-in for parselmouth.Formant for contract-violation tests.

    Gives us a deterministic, fast fixture for asserting that
    ``_extract_formant_tracks`` rejects invalid ``voiced_times`` at the
    boundary. Using a real Sound would hide the contract behind the
    validation that happens earlier inside ``extract_timeline``.
    """

    n_frames = 3

    def get_time_from_frame_number(self, frame_number: int) -> float:
        return 0.1 * frame_number

    def get_value_at_time(self, _formant_index: int, _time: float) -> float:
        return 500.0


def test_extract_formant_tracks_raises_type_error_on_none_voiced_times() -> None:
    """_extract_formant_tracks must reject None voiced_times at the boundary.

    The timeline path calls validate_voiced_times inside
    _extract_formant_tracks; this test locks the boundary check so a future
    refactor that drops the validate call (or removes voiced_times from the
    signature) gets caught here. Parallel to the extract_segment_formants
    tests in test_vowel_formants.py.
    """
    with pytest.raises(TypeError, match="voiced_times is required"):
        _extract_formant_tracks(_FakeFormant(), voiced_times=None)  # type: ignore[arg-type]


def test_extract_formant_tracks_raises_on_2d_voiced_times() -> None:
    with pytest.raises(ValueError, match="must be 1-D"):
        _extract_formant_tracks(
            _FakeFormant(),
            voiced_times=np.array([[0.1, 0.2], [0.3, 0.4]]),
        )


def test_extract_formant_tracks_raises_on_unsorted_voiced_times() -> None:
    with pytest.raises(ValueError, match="sorted ascending"):
        _extract_formant_tracks(
            _FakeFormant(),
            voiced_times=np.array([0.3, 0.1, 0.2]),
        )


def test_extract_formant_tracks_raises_on_nan_voiced_times() -> None:
    with pytest.raises(ValueError, match="finite"):
        _extract_formant_tracks(
            _FakeFormant(),
            voiced_times=np.array([0.1, float("nan"), 0.3]),
        )


def test_extract_timeline_handles_fully_silent_audio() -> None:
    sr = 16_000
    silent = parselmouth.Sound(np.zeros(sr * 2), sampling_frequency=sr)

    result = extract_timeline(silent)

    # Fully silent input means voiced_times is empty. The timeline
    # should still populate without raising, and every formant row
    # should be gated to None.
    assert result.formant_tracks
    assert all(
        f1 is None and f2 is None and f3 is None
        for _, f1, f2, f3 in result.formant_tracks
    )
    assert all(f0 is None for _, f0 in result.pitch_contour)
