"""Tests for realtime PCM recording and WAV finalization."""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np
import pytest

import vocal_analyzer.realtime.recorder as recorder_module
from tests.helpers.streaming_audio import sine_wave
from vocal_analyzer.engine.audio import (
    AudioTooShortError,
    UnusableAudioError,
    load_audio,
    validate_audio,
)
from vocal_analyzer.realtime.recorder import PcmRecorder


def test_pcm_recorder_final_wav_loads_through_existing_audio_loader(tmp_path: Path) -> None:
    fixture = sine_wave(sample_rate_hz=16_000, duration_s=1.1)
    recorder = PcmRecorder(sample_rate_hz=fixture.sample_rate_hz, temp_dir=tmp_path)
    recorder.append_samples(fixture.samples[:8_000])
    recorder.append_samples(fixture.samples[8_000:])

    wav_path = recorder.finalize_wav(tmp_path / "finalized.wav")
    sound = load_audio(wav_path)
    info = validate_audio(sound, wav_path)

    assert wav_path.exists()
    assert not recorder.raw_path.exists()
    assert info.sample_rate == fixture.sample_rate_hz
    assert info.duration_seconds == pytest.approx(1.1, abs=0.01)


def test_pcm_recorder_reports_empty_and_too_short_recordings(tmp_path: Path) -> None:
    empty = PcmRecorder(sample_rate_hz=16_000, temp_dir=tmp_path)
    with pytest.raises(UnusableAudioError, match="empty"):
        empty.finalize_wav(tmp_path / "empty.wav")
    empty.discard()

    short = PcmRecorder(sample_rate_hz=16_000, temp_dir=tmp_path)
    short.append_samples(sine_wave(sample_rate_hz=16_000, duration_s=0.2).samples)
    with pytest.raises(AudioTooShortError, match="too short"):
        short.finalize_wav(tmp_path / "short.wav")
    short.discard()


def test_pcm_recorder_shows_a_just_short_recording_below_the_minimum(tmp_path: Path) -> None:
    recorder = PcmRecorder(sample_rate_hz=16_000, temp_dir=tmp_path)
    recorder.append_samples(sine_wave(sample_rate_hz=16_000, duration_s=0.999).samples)

    with pytest.raises(AudioTooShortError) as excinfo:
        recorder.finalize_wav(tmp_path / "short.wav")
    recorder.discard()

    assert str(excinfo.value) == "Recording is 0.9s — too short to analyze. Minimum is 1.0s."


def test_pcm_recorder_rejects_non_finite_samples(tmp_path: Path) -> None:
    recorder = PcmRecorder(sample_rate_hz=16_000, temp_dir=tmp_path)

    with pytest.raises(UnusableAudioError, match="non-finite"):
        recorder.append_samples(np.array([0.0, np.nan], dtype=np.float32))

    recorder.discard()


def test_pcm_recorder_discard_removes_raw_and_final_wav(tmp_path: Path) -> None:
    recorder = PcmRecorder(sample_rate_hz=16_000, temp_dir=tmp_path)
    recorder.append_samples(sine_wave(sample_rate_hz=16_000, duration_s=1.0).samples)
    raw_path = recorder.raw_path
    wav_path = recorder.finalize_wav(tmp_path / "discard-me.wav")

    assert wav_path.exists()
    recorder.discard()

    assert not raw_path.exists()
    assert not wav_path.exists()


def test_pcm_recorder_discard_removes_partial_wav_after_finalize_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorder = PcmRecorder(sample_rate_hz=16_000, temp_dir=tmp_path)
    recorder.append_samples(sine_wave(sample_rate_hz=16_000, duration_s=1.0).samples)
    raw_path = recorder.raw_path
    wav_path = tmp_path / "partial.wav"

    def fail_open(path: str, mode: str):
        Path(path).write_bytes(b"partial wav")
        raise OSError("disk full")

    monkeypatch.setattr(recorder_module.wave, "open", fail_open)

    with pytest.raises(OSError, match="disk full"):
        recorder.finalize_wav(wav_path)

    assert raw_path.exists()
    assert wav_path.exists()
    with pytest.raises(ValueError, match="finalization failed"):
        recorder.finalize_wav(wav_path)
    recorder.discard()

    assert not raw_path.exists()
    assert not wav_path.exists()


def test_pcm_recorder_accepts_interleaved_float32_pcm(tmp_path: Path) -> None:
    recorder = PcmRecorder(sample_rate_hz=16_000, channel_count=2, temp_dir=tmp_path)
    fixture = sine_wave(sample_rate_hz=16_000, duration_s=1.0)
    stereo = np.column_stack((fixture.samples, fixture.samples * 0.5)).astype("<f4")

    recorder.append_float32_pcm(stereo.tobytes())
    wav_path = recorder.finalize_wav(tmp_path / "stereo.wav")
    sound = load_audio(wav_path)

    with wave.open(str(wav_path), "rb") as wav:
        assert wav.getnchannels() == 2
    assert sound.get_total_duration() == pytest.approx(1.0, abs=0.01)
