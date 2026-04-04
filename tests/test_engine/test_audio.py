"""Tests for direct audio validation helpers."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine.audio import (
    AudioLoadError,
    UnusableAudioError,
    load_audio,
    validate_audio,
)


def test_load_audio_converts_stereo_to_mono(monkeypatch, tmp_path: Path) -> None:
    audio_file = tmp_path / "stereo.wav"
    audio_file.write_bytes(b"fake")

    mono_sound = MagicMock(name="mono_sound")
    stereo_sound = MagicMock(name="stereo_sound")
    stereo_sound.n_channels = 2
    stereo_sound.convert_to_mono.return_value = mono_sound

    monkeypatch.setattr(parselmouth, "Sound", lambda _path: stereo_sound)

    loaded = load_audio(audio_file)

    assert loaded is mono_sound
    stereo_sound.convert_to_mono.assert_called_once_with()


def test_load_audio_returns_mono_unchanged(monkeypatch, tmp_path: Path) -> None:
    audio_file = tmp_path / "mono.wav"
    audio_file.write_bytes(b"fake")

    mono_sound = MagicMock(name="mono_sound")
    mono_sound.n_channels = 1

    monkeypatch.setattr(parselmouth, "Sound", lambda _path: mono_sound)

    loaded = load_audio(audio_file)

    assert loaded is mono_sound
    mono_sound.convert_to_mono.assert_not_called()


def test_load_audio_wraps_praat_errors(monkeypatch, tmp_path: Path) -> None:
    audio_file = tmp_path / "bad.wav"
    audio_file.write_bytes(b"fake")

    monkeypatch.setattr(
        parselmouth,
        "Sound",
        lambda _path: (_ for _ in ()).throw(parselmouth.PraatError("decode failed")),
    )

    with pytest.raises(AudioLoadError, match=r"Failed to load 'bad\.wav': decode failed"):
        load_audio(audio_file)


def test_load_audio_wraps_downmix_praat_errors(monkeypatch, tmp_path: Path) -> None:
    audio_file = tmp_path / "bad-stereo.wav"
    audio_file.write_bytes(b"fake")

    stereo_sound = MagicMock(name="stereo_sound")
    stereo_sound.n_channels = 2
    stereo_sound.convert_to_mono.side_effect = parselmouth.PraatError("downmix failed")

    monkeypatch.setattr(parselmouth, "Sound", lambda _path: stereo_sound)

    with pytest.raises(AudioLoadError, match=r"Failed to load 'bad-stereo\.wav': downmix failed"):
        load_audio(audio_file)


def test_load_audio_does_not_wrap_unexpected_errors(monkeypatch, tmp_path: Path) -> None:
    audio_file = tmp_path / "huge.wav"
    audio_file.write_bytes(b"fake")

    monkeypatch.setattr(
        parselmouth,
        "Sound",
        lambda _path: (_ for _ in ()).throw(MemoryError("out of memory")),
    )

    with pytest.raises(MemoryError, match="out of memory"):
        load_audio(audio_file)


def test_validate_audio_rejects_empty_sound() -> None:
    sound = parselmouth.Sound(np.array([]), sampling_frequency=44_100)

    with pytest.raises(UnusableAudioError, match="empty"):
        validate_audio(sound, Path("empty.wav"))


def test_validate_audio_rejects_non_finite_samples() -> None:
    sound = parselmouth.Sound(np.full(44_100, np.nan), sampling_frequency=44_100)

    with pytest.raises(UnusableAudioError, match="non-finite"):
        validate_audio(sound, Path("nan.wav"))
