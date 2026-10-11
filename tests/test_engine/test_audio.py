"""Tests for direct audio validation helpers."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine import audio
from vocal_analyzer.engine.audio import (
    MEMORY_BUDGET_BYTES,
    PREPROCESS_TARGET_HZ,
    AudioLoadError,
    AudioTooShortError,
    load_audio,
    preprocess_audio,
    validate_audio,
)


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


def _stereo_tone(seconds: float, sample_rate: int) -> parselmouth.Sound:
    times = np.arange(int(seconds * sample_rate)) / sample_rate
    tone = 0.5 * np.sin(2 * np.pi * 220 * times)
    return parselmouth.Sound(np.vstack([tone, tone]), sampling_frequency=sample_rate)


def _pitch_hz(sound: parselmouth.Sound) -> float:
    return parselmouth.praat.call(sound.to_pitch(), "Get mean", 0, 0, "Hertz")


def test_load_audio_reads_flac(tmp_path: Path) -> None:
    flac = tmp_path / "voice.flac"
    _stereo_tone(2.0, 44_100).save(str(flac), parselmouth.SoundFileFormat.FLAC)

    sound = load_audio(flac)

    assert sound.n_channels == 1
    assert sound.get_total_duration() == pytest.approx(2.0)
    assert _pitch_hz(sound) == pytest.approx(220, abs=1)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
def test_load_audio_transcodes_m4a_with_ffmpeg(tmp_path: Path) -> None:
    wav = tmp_path / "source.wav"
    _stereo_tone(2.0, 48_000).save(str(wav), parselmouth.SoundFileFormat.WAV)
    m4a = tmp_path / "Voice Memo.m4a"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(wav), str(m4a)], check=True)

    sound = load_audio(m4a)

    assert sound.n_channels == 1
    assert sound.sampling_frequency == 48_000
    assert sound.get_total_duration() == pytest.approx(2.0, abs=0.05)
    assert _pitch_hz(sound) == pytest.approx(220, abs=1)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
def test_load_audio_reports_an_m4a_ffmpeg_cannot_read(tmp_path: Path) -> None:
    m4a = tmp_path / "broken.m4a"
    m4a.write_bytes(b"not audio")

    with pytest.raises(AudioLoadError, match=r"Failed to load 'broken\.m4a': .+"):
        load_audio(m4a)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
def test_load_audio_refuses_an_m4a_that_decodes_past_the_memory_budget(
    monkeypatch, tmp_path: Path
) -> None:
    wav = tmp_path / "source.wav"
    _stereo_tone(3.0, 48_000).save(str(wav), parselmouth.SoundFileFormat.WAV)
    m4a = tmp_path / "long.m4a"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(wav), str(m4a)], check=True)
    # 3 s of 48 kHz stereo is 1.1 MB as float64: within budget on disk, over it decoded.
    monkeypatch.setattr(audio, "MEMORY_BUDGET_BYTES", 1_000_000)

    with pytest.raises(AudioLoadError, match="File is too large"):
        load_audio(m4a)


def test_load_audio_refuses_a_flac_that_decodes_past_the_memory_budget(
    monkeypatch, tmp_path: Path
) -> None:
    flac = tmp_path / "long.flac"
    _stereo_tone(3.0, 48_000).save(str(flac), parselmouth.SoundFileFormat.FLAC)
    monkeypatch.setattr(audio, "MEMORY_BUDGET_BYTES", 2_000_000)

    with pytest.raises(AudioLoadError, match="File is too large"):
        load_audio(flac)


def test_load_audio_refuses_a_flac_whose_header_gives_no_length(tmp_path: Path) -> None:
    flac = tmp_path / "unknown-length.flac"
    _stereo_tone(2.0, 44_100).save(str(flac), parselmouth.SoundFileFormat.FLAC)
    data = bytearray(flac.read_bytes())
    # Total samples is the low 36 bits of STREAMINFO bytes 13-17; 0 means unknown.
    data[21] &= 0xF0
    data[22:26] = bytes(4)
    flac.write_bytes(bytes(data))

    with pytest.raises(AudioLoadError, match="does not give the recording's length"):
        load_audio(flac)


# MPEG-1 Layer III, 128 kbit/s, 44.1 kHz, mono, no padding: 417-byte frames of 1152 samples,
# so each frame decodes to 1152 * 8 = 9216 bytes of float64.
_MP3_MONO_FRAME = bytes([0xFF, 0xFB, 0x90, 0xC0]) + bytes(413)
_ID3V2_TAG = b"ID3" + bytes([4, 0, 0, 0, 0, 0, 20]) + bytes(20)
_ID3V1_TAG = b"TAG" + bytes(125)


def test_load_audio_bounds_an_mp3_by_its_decoded_length(monkeypatch, tmp_path: Path) -> None:
    mp3 = tmp_path / "voice.mp3"
    mp3.write_bytes(_ID3V2_TAG + _MP3_MONO_FRAME * 39 + _ID3V1_TAG)
    # 39 frames decode to 359,424 bytes; the file is 16 kB, well inside the 4x estimate.
    monkeypatch.setattr(audio, "MEMORY_BUDGET_BYTES", 359_423)
    with pytest.raises(AudioLoadError, match="File is too large"):
        load_audio(mp3)

    monkeypatch.setattr(audio, "MEMORY_BUDGET_BYTES", 359_424)
    assert load_audio(mp3).get_total_duration() == pytest.approx(1.0, abs=0.03)


def test_load_audio_counts_mp3_frames_after_damaged_bytes(monkeypatch, tmp_path: Path) -> None:
    mp3 = tmp_path / "joined.mp3"
    mp3.write_bytes(_MP3_MONO_FRAME * 20 + b"junk\xff\x00" + _MP3_MONO_FRAME * 20)
    # 20 frames decode to 184,320 bytes and all 40 to 368,640.
    monkeypatch.setattr(audio, "MEMORY_BUDGET_BYTES", 300_000)

    with pytest.raises(AudioLoadError, match="File is too large"):
        load_audio(mp3)


def test_load_audio_refuses_an_mp3_without_frames(tmp_path: Path) -> None:
    mp3 = tmp_path / "empty.mp3"
    mp3.write_bytes(_ID3V2_TAG + bytes(500))

    with pytest.raises(AudioLoadError, match=r"'empty\.mp3': no MP3 audio frames were found"):
        load_audio(mp3)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
def test_load_audio_refuses_an_encoded_mp3_that_decodes_past_the_memory_budget(
    monkeypatch, tmp_path: Path
) -> None:
    wav = tmp_path / "source.wav"
    _stereo_tone(3.0, 48_000).save(str(wav), parselmouth.SoundFileFormat.WAV)
    mp3 = tmp_path / "long.mp3"
    subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-i", str(wav), "-b:a", "128k", str(mp3)],
        check=True,
    )
    assert load_audio(mp3).get_total_duration() == pytest.approx(3.0, abs=0.05)

    # 3 s of 48 kHz stereo is 2.3 MB as float64; the 48 kB file passes the 4x estimate.
    monkeypatch.setattr(audio, "MEMORY_BUDGET_BYTES", 2_000_000)
    with pytest.raises(AudioLoadError, match="File is too large"):
        load_audio(mp3)


def test_load_audio_names_ffmpeg_when_an_m4a_cannot_be_transcoded(
    monkeypatch, tmp_path: Path
) -> None:
    m4a = tmp_path / "memo.m4a"
    m4a.write_bytes(b"fake")
    monkeypatch.setattr(shutil, "which", lambda _name: None)

    with pytest.raises(AudioLoadError, match="needs ffmpeg"):
        load_audio(m4a)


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


def test_validate_audio_shows_a_just_short_recording_below_the_minimum(tmp_path: Path) -> None:
    sound = parselmouth.Sound(np.full(15_360, 0.1), sampling_frequency=16_000)  # 0.96 s

    with pytest.raises(AudioTooShortError) as excinfo:
        validate_audio(sound, tmp_path / "clip.wav")

    assert str(excinfo.value) == "Recording is 0.9s — too short to analyze. Minimum is 1.0s."
