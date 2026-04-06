"""Tests for the analysis orchestrator."""

from pathlib import Path

import numpy as np
import parselmouth
import pytest

import vocal_analyzer.engine.analyzer as analyzer_module
from vocal_analyzer.engine.analyzer import AnalysisConfig, analyze_file, analyze_sound
from vocal_analyzer.engine.audio import AudioTooShortError, UnusableAudioError
from vocal_analyzer.models.results import VoiceQualityResult


def test_full_analysis_pipeline(sine_200hz: parselmouth.Sound):
    result = analyze_sound(sine_200hz, file_path="test.wav")

    assert result.audio_info.duration_seconds > 0
    assert result.pitch.median > 0
    assert result.pitch.percentage_voiced > 0
    # HNR may be 0 for pure sine, just check it exists
    assert isinstance(result.harmonicity.mean_hnr_db, float)
    assert result.intensity is not None
    assert result.intensity.mean_db is not None
    assert result.voice_quality is not None
    assert result.spectral_tilt == result.voice_quality.raw_h1_h2_db
    assert result.timestamp  # should be set


def test_build_measurement_warnings_respects_scientific_thresholds() -> None:
    warnings = analyzer_module._build_measurement_warnings(
        pitch_median_hz=210.0,
        f1_median_hz=240.0,
        has_voice_quality=True,
    )

    assert any("High F0" in warning for warning in warnings)
    assert any("above 175 Hz" in warning for warning in warnings)
    assert any("source-filter coupling" in warning for warning in warnings)


def test_build_measurement_warnings_skips_untriggered_conditions() -> None:
    warnings = analyzer_module._build_measurement_warnings(
        pitch_median_hz=150.0,
        f1_median_hz=400.0,
        has_voice_quality=False,
    )

    assert warnings == []


def test_custom_config(sine_200hz: parselmouth.Sound):
    config = AnalysisConfig(pitch_floor=100.0, pitch_ceiling=400.0)
    result = analyze_sound(sine_200hz, config=config, file_path="test.wav")
    assert result.pitch.median > 0


def test_analyze_sound_propagates_spectral_tilt(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        analyzer_module,
        "extract_corrected_voice_quality",
        lambda *_args, **_kwargs: VoiceQualityResult(
            raw_h1_h2_db=4.2,
            corrected_h1_h2_db=3.1,
            preferred_metric="corrected_h1_h2",
        ),
    )

    result = analyze_sound(sine_200hz, file_path="test.wav")

    assert result.spectral_tilt == 4.2
    assert result.voice_quality is not None
    assert result.voice_quality.corrected_h1_h2_db == 3.1


def test_analyze_sound_tolerates_missing_spectral_tilt(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        analyzer_module,
        "extract_corrected_voice_quality",
        lambda *_args, **_kwargs: None,
    )

    result = analyze_sound(sine_200hz, file_path="test.wav")

    assert result.spectral_tilt is None
    assert result.voice_quality is None


def test_analyze_sound_rejects_short_audio(short_sine: parselmouth.Sound):
    with pytest.raises(AudioTooShortError, match="too short to analyze"):
        analyze_sound(short_sine, file_path="short.wav")


def test_analyze_sound_rejects_silence(silence: parselmouth.Sound):
    with pytest.raises(UnusableAudioError, match="no voiced audio"):
        analyze_sound(silence, file_path="silence.wav")


def test_analyze_sound_rejects_constant_unvoiced_audio():
    sound = parselmouth.Sound(np.ones(44_100 * 2) * 0.1, sampling_frequency=44_100)

    with pytest.raises(UnusableAudioError, match="no voiced audio"):
        analyze_sound(sound, file_path="constant.wav")


def test_analyze_sound_rejects_empty_audio():
    sound = parselmouth.Sound(np.array([]), sampling_frequency=44_100)

    with pytest.raises(UnusableAudioError, match="empty"):
        analyze_sound(sound, file_path="empty.wav")


def test_analyze_sound_rejects_non_finite_audio():
    sound = parselmouth.Sound(np.full(44_100, np.nan), sampling_frequency=44_100)

    with pytest.raises(UnusableAudioError, match="non-finite"):
        analyze_sound(sound, file_path="nan.wav")


def _write_wav(path: Path, samples: np.ndarray, *, sample_rate: int = 44_100) -> None:
    sound = parselmouth.Sound(samples, sampling_frequency=sample_rate)
    sound.save(str(path), parselmouth.SoundFileFormat.WAV)


def test_adaptive_pitch_floor_propagates_to_hnr(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Adaptive floor should be passed to HNR extraction, not config defaults."""
    captured: dict[str, float] = {}
    original_extract_hnr = analyzer_module.extract_hnr

    def spy_extract_hnr(sound, min_pitch=75.0):
        captured["min_pitch"] = min_pitch
        return original_extract_hnr(sound, min_pitch=min_pitch)

    monkeypatch.setattr(analyzer_module, "extract_hnr", spy_extract_hnr)

    result = analyze_sound(sine_200hz, file_path="test.wav")

    assert "min_pitch" in captured
    assert result.pitch.effective_floor_hz is not None
    assert captured["min_pitch"] == result.pitch.effective_floor_hz


def test_adaptive_pitch_disabled_via_config(
    sine_200hz: parselmouth.Sound,
) -> None:
    config = AnalysisConfig(adaptive_pitch=False)
    result = analyze_sound(sine_200hz, config=config, file_path="test.wav")
    assert result.pitch.effective_floor_hz == 75.0
    assert result.pitch.effective_ceiling_hz == 600.0


def test_analyze_file_downmixes_stereo_without_changing_results(tmp_path: Path) -> None:
    sample_rate = 44_100
    duration = 3.0
    amplitude = 0.2
    t = np.linspace(0, duration, int(sample_rate * duration), endpoint=False)
    mono_samples = amplitude * np.sin(2 * np.pi * 200 * t)
    stereo_samples = np.vstack([mono_samples, mono_samples])

    mono_path = tmp_path / "mono.wav"
    stereo_path = tmp_path / "stereo.wav"
    _write_wav(mono_path, mono_samples, sample_rate=sample_rate)
    _write_wav(stereo_path, stereo_samples, sample_rate=sample_rate)

    mono_result = analyze_file(mono_path)
    stereo_result = analyze_file(stereo_path)

    assert mono_result.audio_info.num_channels == 1
    assert stereo_result.audio_info.num_channels == 1
    assert stereo_result.audio_info.sample_rate == mono_result.audio_info.sample_rate
    assert stereo_result.audio_info.duration_seconds == pytest.approx(
        mono_result.audio_info.duration_seconds,
        abs=0.01,
    )

    assert stereo_result.pitch.mean == pytest.approx(mono_result.pitch.mean, abs=0.01)
    assert stereo_result.pitch.median == pytest.approx(mono_result.pitch.median, abs=0.01)
    assert stereo_result.pitch.percentage_voiced == pytest.approx(
        mono_result.pitch.percentage_voiced,
        abs=0.001,
    )

    assert mono_result.formants.whole_recording is not None
    assert stereo_result.formants.whole_recording is not None
    assert stereo_result.formants.whole_recording.f1_median == pytest.approx(
        mono_result.formants.whole_recording.f1_median,
        abs=0.01,
    )
    assert stereo_result.formants.whole_recording.f2_median == pytest.approx(
        mono_result.formants.whole_recording.f2_median,
        abs=0.01,
    )
    assert stereo_result.formants.whole_recording.f3_median == pytest.approx(
        mono_result.formants.whole_recording.f3_median,
        abs=0.01,
    )

    assert stereo_result.harmonicity.mean_hnr_db == pytest.approx(
        mono_result.harmonicity.mean_hnr_db,
        abs=0.01,
    )
