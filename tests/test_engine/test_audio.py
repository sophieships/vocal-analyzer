"""Tests for direct audio validation helpers."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine.audio import (
    MEMORY_BUDGET_BYTES,
    PREPROCESS_TARGET_HZ,
    AudioLoadError,
    UnusableAudioError,
    load_audio,
    preprocess_audio,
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


def test_preprocess_audio_downsamples_high_sample_rate() -> None:
    sound = parselmouth.Sound(
        np.sin(np.linspace(0, 2 * np.pi * 200, 44_100)),
        sampling_frequency=44_100,
    )

    result = preprocess_audio(sound)

    assert int(result.sampling_frequency) == PREPROCESS_TARGET_HZ


def test_preprocess_audio_skips_when_at_target() -> None:
    sound = parselmouth.Sound(
        np.sin(np.linspace(0, 2 * np.pi * 200, 16_000)),
        sampling_frequency=16_000,
    )

    result = preprocess_audio(sound)

    assert result is sound


def test_preprocess_audio_skips_below_target() -> None:
    sound = parselmouth.Sound(
        np.sin(np.linspace(0, 2 * np.pi * 200, 8_000)),
        sampling_frequency=8_000,
    )

    result = preprocess_audio(sound)

    assert result is sound


def test_check_file_size_skips_on_oserror(monkeypatch, tmp_path: Path) -> None:
    from vocal_analyzer.engine.audio import _check_file_size

    unreadable = tmp_path / "unreadable.wav"
    unreadable.write_bytes(b"fake")

    monkeypatch.setattr(
        Path, "stat", lambda *_args, **_kwargs: (_ for _ in ()).throw(PermissionError("denied"))
    )

    # Should return without raising — falls through to parselmouth.
    _check_file_size(unreadable)


def test_check_file_size_accepts_file_at_exact_boundary(monkeypatch, tmp_path: Path) -> None:
    from vocal_analyzer.engine.audio import _check_file_size

    boundary_file = tmp_path / "boundary.wav"
    boundary_file.write_bytes(b"fake")

    exact_boundary = MEMORY_BUDGET_BYTES // 4
    original_stat = Path.stat

    def patched_stat(self, *args, **kwargs):
        result = original_stat(self, *args, **kwargs)
        if self == boundary_file:
            return type(result)(
                (
                    result.st_mode,
                    result.st_ino,
                    result.st_dev,
                    result.st_nlink,
                    result.st_uid,
                    result.st_gid,
                    exact_boundary,
                    int(result.st_atime),
                    int(result.st_mtime),
                    int(result.st_ctime),
                )
            )
        return result

    monkeypatch.setattr(Path, "stat", patched_stat)

    # estimated == MEMORY_BUDGET_BYTES exactly — should pass (strict >).
    _check_file_size(boundary_file)


def test_check_file_size_rejects_oversized_file(monkeypatch, tmp_path: Path) -> None:
    from vocal_analyzer.engine.audio import _check_file_size

    huge_file = tmp_path / "huge.wav"
    huge_file.write_bytes(b"fake")

    fake_size = (MEMORY_BUDGET_BYTES // 4) + 1
    original_stat = Path.stat

    def patched_stat(self, *args, **kwargs):
        result = original_stat(self, *args, **kwargs)
        if self == huge_file:
            # Return an os.stat_result-like with inflated st_size
            return type(result)(
                (
                    result.st_mode,
                    result.st_ino,
                    result.st_dev,
                    result.st_nlink,
                    result.st_uid,
                    result.st_gid,
                    fake_size,
                    int(result.st_atime),
                    int(result.st_mtime),
                    int(result.st_ctime),
                )
            )
        return result

    monkeypatch.setattr(Path, "stat", patched_stat)

    with pytest.raises(AudioLoadError, match="too large"):
        _check_file_size(huge_file)


def test_validate_audio_rejects_empty_sound() -> None:
    sound = parselmouth.Sound(np.array([]), sampling_frequency=44_100)

    with pytest.raises(UnusableAudioError, match="empty"):
        validate_audio(sound, Path("empty.wav"))


def test_validate_audio_rejects_non_finite_samples() -> None:
    sound = parselmouth.Sound(np.full(44_100, np.nan), sampling_frequency=44_100)

    with pytest.raises(UnusableAudioError, match="non-finite"):
        validate_audio(sound, Path("nan.wav"))
