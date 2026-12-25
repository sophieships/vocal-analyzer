"""Unreadable-recording errors reach shared screens, so they must not name folders."""

import subprocess
from pathlib import Path

import pytest

from vocal_analyzer.engine.audio import AudioLoadError, _load_failed, load_audio


@pytest.mark.parametrize("relative", [False, True])
def test_load_audio_error_omits_the_folder_praat_names(
    monkeypatch, tmp_path: Path, relative: bool
) -> None:
    (tmp_path / "account name").mkdir()
    audio_file = Path("account name/broken.wav")
    monkeypatch.chdir(tmp_path)
    audio_file.write_bytes(b"not audio" * 20)

    with pytest.raises(AudioLoadError, match=r"Not an audio file.*\n.*“broken\.wav”"):
        load_audio(audio_file if relative else audio_file.absolute())


@pytest.mark.parametrize("failing_step", ["ffmpeg", "praat"])
def test_load_audio_error_omits_the_decode_folder(
    monkeypatch, tmp_path: Path, failing_step: str
) -> None:
    m4a = tmp_path / "voice.m4a"
    m4a.write_bytes(b"fake")
    decoded: list[Path] = []

    def run(command: list[str], **_kwargs: object) -> None:
        decoded.append(Path(command[-1]))
        if failing_step == "ffmpeg":
            raise subprocess.CalledProcessError(
                1, command, stderr=f"Error opening output {decoded[0]}: No space left on device"
            )
        decoded[0].write_bytes(b"not audio" * 20)

    monkeypatch.setattr("vocal_analyzer.engine.audio.ffmpeg_available", lambda: True)
    monkeypatch.setattr(subprocess, "run", run)

    with pytest.raises(AudioLoadError, match=r"^Failed to load 'voice\.m4a': ") as caught:
        load_audio(m4a)

    expected = "No space left on device" if failing_step == "ffmpeg" else "Not an audio file"
    assert expected in str(caught.value)
    assert str(decoded[0].parent) not in str(caught.value)


def test_missing_recording_error_omits_its_folder(tmp_path: Path) -> None:
    with pytest.raises(AudioLoadError) as caught:
        load_audio(tmp_path / "gone.wav")

    assert str(caught.value) == "File not found: gone.wav"


def test_only_whole_folder_names_are_removed() -> None:
    reason = "/data/x.wav and /data/tmp failed, not /database/t"

    assert str(_load_failed(Path("/data/x.wav"), reason)) == (
        "Failed to load 'x.wav': x.wav and tmp failed, not /database/t"
    )
