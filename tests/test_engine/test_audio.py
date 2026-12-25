"""Tests for direct audio validation helpers."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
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

    with pytest.raises(AudioLoadError, match=r"Failed to load 'broken\.m4a': .+") as caught:
        load_audio(m4a)
    assert str(tmp_path) not in str(caught.value)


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


# MPEG-1 Layer III, 128 kbit/s, 44.1 kHz, mono, no padding: 417-byte frames of 1152 samples.
# Praat drops 625 samples of decoder delay and decodes the last frame only when bytes
# follow it, so n frames and a trailing tag decode to n * 1152 - 625 samples.
_MP3_MONO_FRAME = bytes([0xFF, 0xFB, 0x90, 0xC0]) + bytes(413)
_ID3V1_TAG = b"TAG" + bytes(125)
# The same frame with bitrate index 0 (free format): 32 bytes, no length in the header.
_MP3_FREE_FRAME = bytes([0xFF, 0xFB, 0x00, 0xC0]) + bytes(28)
# MPEG-2.5 Layer III, 64 kbit/s, 11,025 Hz, mono: 417 bytes, 576 samples.
_MP3_MPEG25_FRAME = bytes([0xFF, 0xE3, 0x80, 0xC0]) + bytes(413)
# MPEG-1 Layer I, 384 kbit/s, 44.1 kHz, mono: 416 bytes, 384 samples.
_MP3_LAYER1_FRAME = bytes([0xFF, 0xFF, 0xC0, 0xC0]) + bytes(412)
# MPEG-1 Layer II, 160 kbit/s, 44.1 kHz, mono: 522 bytes, 1152 samples.
_MP3_LAYER2_FRAME = bytes([0xFF, 0xFD, 0x90, 0xC0]) + bytes(518)


def _id3v2_header(declared_size: int, flags: int = 0) -> bytes:
    size = bytes((declared_size >> shift) & 0x7F for shift in (21, 14, 7, 0))
    return b"ID3" + bytes([4, 0, flags]) + size


_ID3V2_TAG = _id3v2_header(20) + bytes(20)


def _vbr_header_frame(tag: bytes) -> bytes:
    # A Xing or Info tag after the 17-byte mono side information, claiming a million frames.
    frame = bytearray(_MP3_MONO_FRAME)
    frame[21:33] = tag + (1).to_bytes(4, "big") + (1_000_000).to_bytes(4, "big")
    return bytes(frame)


def test_load_audio_bounds_an_mp3_by_its_decoded_length(monkeypatch, tmp_path: Path) -> None:
    mp3 = tmp_path / "voice.mp3"
    mp3.write_bytes(_ID3V2_TAG + _MP3_MONO_FRAME * 39 + _ID3V1_TAG)
    # 39 frames decode to 39 * 1152 - 625 = 44,303 samples, 354,424 bytes of float64;
    # the file is 16 kB, well inside the 4x estimate.
    monkeypatch.setattr(audio, "MEMORY_BUDGET_BYTES", 354_423)
    with pytest.raises(AudioLoadError, match="File is too large"):
        load_audio(mp3)

    monkeypatch.setattr(audio, "MEMORY_BUDGET_BYTES", 354_424)
    assert load_audio(mp3).get_number_of_samples() == 44_303


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(_MP3_MONO_FRAME * 2 + _MP3_FREE_FRAME * 1000, id="free-format-after-sync"),
        pytest.param(_MP3_FREE_FRAME * 500 + _MP3_MONO_FRAME * 2, id="free-format-before-sync"),
        pytest.param(_id3v2_header(0) + bytes(50) + _MP3_MONO_FRAME * 40, id="id3-size-too-small"),
        pytest.param(_id3v2_header(30 * 417) + _MP3_MONO_FRAME * 40, id="id3-size-too-large"),
        pytest.param(
            _id3v2_header(20, 0x10) + bytes(20) + _MP3_MONO_FRAME * 40, id="id3-footer-flag"
        ),
        pytest.param(
            _ID3V2_TAG + _id3v2_header(30) + bytes(30) + _MP3_MONO_FRAME * 40, id="id3-twice"
        ),
        pytest.param(
            _MP3_MONO_FRAME * 20 + b"junk\xff\x00" + _MP3_MONO_FRAME * 20, id="junk-between-frames"
        ),
        pytest.param(_MP3_MONO_FRAME * 40 + _MP3_MONO_FRAME[:200], id="last-frame-past-eof"),
        pytest.param(_MP3_MPEG25_FRAME * 80, id="mpeg-2.5"),
        pytest.param(_MP3_LAYER1_FRAME * 120, id="layer-1"),
        pytest.param(_MP3_LAYER2_FRAME * 40, id="layer-2"),
        pytest.param(_vbr_header_frame(b"Xing") + _MP3_MONO_FRAME * 40, id="xing-header"),
        pytest.param(_vbr_header_frame(b"Info") + _MP3_MONO_FRAME * 40, id="info-header"),
    ],
)
def test_load_audio_caps_an_mp3_at_the_samples_praat_decodes(
    monkeypatch, tmp_path: Path, content: bytes
) -> None:
    mp3 = tmp_path / "crafted.mp3"
    mp3.write_bytes(content)
    decoded = parselmouth.Sound(str(mp3))
    decoded_bytes = decoded.get_number_of_samples() * decoded.n_channels * 8

    monkeypatch.setattr(audio, "MEMORY_BUDGET_BYTES", decoded_bytes - 1)
    with pytest.raises(AudioLoadError, match="File is too large"):
        load_audio(mp3)

    monkeypatch.setattr(audio, "MEMORY_BUDGET_BYTES", decoded_bytes)
    assert load_audio(mp3).get_number_of_samples() == decoded.get_number_of_samples()


def test_load_audio_caps_an_mp3_in_the_browser_runtime(monkeypatch, tmp_path: Path) -> None:
    def no_processes(*_args, **_kwargs):
        raise OSError("processes are not supported")

    # Pyodide reports this platform and cannot start a process.
    monkeypatch.setattr(sys, "platform", "emscripten")
    monkeypatch.setattr(subprocess, "run", no_processes)
    mp3 = tmp_path / "crafted.mp3"
    mp3.write_bytes(_MP3_MONO_FRAME * 2 + _MP3_FREE_FRAME * 1000)
    # Praat decodes 1,152,527 mono samples, 9,220,216 bytes of float64.
    monkeypatch.setattr(audio, "MEMORY_BUDGET_BYTES", 9_220_215)
    with pytest.raises(AudioLoadError, match="File is too large"):
        load_audio(mp3)

    monkeypatch.setattr(audio, "MEMORY_BUDGET_BYTES", 9_220_216)
    assert load_audio(mp3).get_number_of_samples() == 1_152_527


@pytest.mark.parametrize(
    "content",
    [
        # Praat raises on macOS and divides by zero (SIGFPE) on x86 Linux.
        pytest.param(_ID3V2_TAG + bytes(500), id="no-frames"),
        # Praat segfaults.
        pytest.param(_ID3V2_TAG + _MP3_MONO_FRAME * 2, id="id3-then-two-frames"),
    ],
)
def test_load_audio_refuses_an_mp3_praat_cannot_scan(tmp_path: Path, content: bytes) -> None:
    mp3 = tmp_path / "broken.mp3"
    mp3.write_bytes(content)

    with pytest.raises(
        AudioLoadError, match=r"'broken\.mp3': Praat could not read any MP3 audio frames"
    ):
        load_audio(mp3)


def _stub_mp3_probe(monkeypatch, tmp_path: Path, body: str) -> Path:
    """Run `body` as the MP3 probe child; the child writes its process id to the returned file."""
    pid_file = tmp_path / "probe.pid"
    stub = tmp_path / "probe.sh"
    stub.write_text(f"#!/bin/sh\necho $$ > '{pid_file}'\n{body}\n")
    stub.chmod(0o755)
    monkeypatch.setattr(sys, "executable", str(stub))
    return pid_file


def _process_is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_load_audio_refuses_an_mp3_whose_probe_fails(monkeypatch, tmp_path: Path) -> None:
    pid_file = _stub_mp3_probe(monkeypatch, tmp_path, "exit 1")
    mp3 = tmp_path / "voice.mp3"
    mp3.write_bytes(_MP3_MONO_FRAME * 40)

    with pytest.raises(
        AudioLoadError, match=r"^Failed to load 'voice\.mp3': the MP3 scan exited with status 1\.$"
    ):
        load_audio(mp3)
    assert not _process_is_running(int(pid_file.read_text()))


def test_load_audio_refuses_an_mp3_whose_probe_runs_too_long(monkeypatch, tmp_path: Path) -> None:
    # exec keeps the stub's process id, so the recorded id is the sleeping child.
    pid_file = _stub_mp3_probe(monkeypatch, tmp_path, "exec sleep 60")
    monkeypatch.setattr(audio, "MP3_PROBE_TIMEOUT_SECONDS", 0.5)
    mp3 = tmp_path / "voice.mp3"
    mp3.write_bytes(_MP3_MONO_FRAME * 40)

    with pytest.raises(
        AudioLoadError,
        match=r"^Failed to load 'voice\.mp3': scanning the MP3 took longer than 0\.5 seconds\.$",
    ):
        load_audio(mp3)
    assert not _process_is_running(int(pid_file.read_text()))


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


@pytest.mark.parametrize("rate", [16_000, 16_000.25])
def test_preprocess_audio_skips_when_rounded_rate_is_at_target(rate: float) -> None:
    sound = parselmouth.Sound(
        np.sin(np.linspace(0, 2 * np.pi * 200, 16_000)),
        sampling_frequency=rate,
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


def test_damaged_mp3_raises_audio_load_error_without_panicking(tmp_path: Path) -> None:
    import base64

    import vocal_analyzer_core

    damaged = base64.b64decode(
        "/+MoxA8gU67MyY9oAFZ+QYv3ALuKShMVUnj+Gwq7cwBsBDksgWDUJFOdACGOwM0zEnADYIpqyeeRicZMP50nqWNR"
        "/K0y70Eqi4PJLJ/OMRl57nM2dNMu1Iov6uPht9I9pjyVUrat/8/2/3S79Xv/WX3fW3/nVa0um3RbMes0WirIgghP"
        "5NuAAbSx0R/pAhAB/+MoxBAdEgrSX7soAIyUPR9aS7ZHWle7/a1xKYP5V3/LWtHYQiLzGf6B8eSb8oTAOOUVMZ1y"
        "CYOJh6Y1c7xMeRfVTjyh91/OgfOQcSanD5yuD4OJ4g+CAIBhnKFx3xcBJ7gmY/qULFwwGxCs+J3hCzuqEFLhA0Ab"
        "/VOCMACwQ2+s4mFTDuPJGj9aBPwqi5Oc/w=="
    )
    with pytest.raises(ValueError, match="Invalid MPEG audio data"):
        vocal_analyzer_core.decode_mp3(damaged, 2**28)

    path = tmp_path / "damaged.mp3"
    path.write_bytes(damaged)
    with pytest.raises(AudioLoadError):
        load_audio(path)
