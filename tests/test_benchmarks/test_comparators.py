"""Tests for optional external comparators."""

from __future__ import annotations

import builtins
from pathlib import Path

import pytest

from benchmarks.validation import comparators


def test_pyin_pitch_reports_skipped_when_librosa_missing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    real_import = builtins.__import__

    def _blocked_import(name: str, *args: object, **kwargs: object) -> object:
        if name == "librosa":
            raise ImportError("librosa not installed")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _blocked_import)

    result = comparators.pyin_pitch(tmp_path / "nonexistent.wav")

    assert result["comparator"] == "pyin"
    assert result["status"] == "skipped"
    assert result["reason"] == "dep_missing"
    assert result["values"] == {}


def test_pyin_pitch_reports_error_when_audio_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("librosa")

    result = comparators.pyin_pitch(Path("/tmp/definitely-not-a-real-audio-file.wav"))

    assert result["status"] == "error"
    assert result["reason"] is not None
    assert "audio_missing" in result["reason"]


def test_pyin_pitch_error_reason_includes_exception_type(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A narrowed librosa failure must stamp the exception class into reason."""
    librosa = pytest.importorskip("librosa")

    audio_path = tmp_path / "fake.wav"
    audio_path.write_bytes(b"")  # exists, so the early audio_missing guard is skipped

    def _raise_value_error(*_args: object, **_kwargs: object) -> tuple[object, int]:
        raise ValueError("synthetic decode failure")

    monkeypatch.setattr(librosa, "load", _raise_value_error)

    result = comparators.pyin_pitch(audio_path)

    assert result["status"] == "error"
    assert result["reason"] is not None
    assert result["reason"].startswith("load_failed: ValueError:")


def test_pyin_pitch_returns_median_when_librosa_available(tmp_path: Path) -> None:
    librosa = pytest.importorskip("librosa")
    numpy = pytest.importorskip("numpy")
    soundfile = pytest.importorskip("soundfile")

    sample_rate = 22_050
    duration_seconds = 1.0
    frequency_hz = 220.0
    samples = numpy.sin(
        2
        * numpy.pi
        * frequency_hz
        * numpy.linspace(0.0, duration_seconds, int(sample_rate * duration_seconds), endpoint=False)
    ).astype("float32")
    audio_path = tmp_path / "sine.wav"
    soundfile.write(audio_path, samples, sample_rate)

    # Sanity-check the fixture encodes a tone librosa can read.
    loaded, loaded_sr = librosa.load(str(audio_path), sr=None, mono=True)
    assert loaded.size > 0
    assert loaded_sr == sample_rate

    result = comparators.pyin_pitch(audio_path)

    assert result["status"] == "ok"
    assert "median_hz" in result["values"]
    assert abs(result["values"]["median_hz"] - frequency_hz) < 10.0
