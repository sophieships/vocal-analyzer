"""Smoke tests for the FormantPath evaluation spike."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import parselmouth
import pytest

from spikes.formantpath_eval import (
    compare_entry,
    compute_summary,
    write_json_report,
)


@pytest.fixture()
def sine_wav(tmp_path: Path) -> Path:
    """Write a 200 Hz sine wave to a temp WAV file."""
    sr = 44100
    duration = 3.0
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = np.sin(2 * np.pi * 200 * t)
    sound = parselmouth.Sound(samples, sampling_frequency=sr)
    wav_path = tmp_path / "sine_200hz.wav"
    sound.save(str(wav_path), parselmouth.SoundFileFormat.WAV)
    return wav_path


@pytest.fixture()
def silence_wav(tmp_path: Path) -> Path:
    """Write silence to a temp WAV file."""
    sr = 44100
    samples = np.zeros(int(sr * 2.0))
    sound = parselmouth.Sound(samples, sampling_frequency=sr)
    wav_path = tmp_path / "silence.wav"
    sound.save(str(wav_path), parselmouth.SoundFileFormat.WAV)
    return wav_path


def test_compare_entry_returns_none_for_silence(silence_wav: Path) -> None:
    """Silent audio returns None (too few voiced frames)."""
    result = compare_entry("silence", "synthetic", str(silence_wav))
    assert result is None


def test_json_report_schema(sine_wav: Path, tmp_path: Path) -> None:
    """JSON report has expected top-level structure."""
    result = compare_entry("test-sine", "synthetic", str(sine_wav))
    assert result is not None

    from spikes.formantpath_eval import SuiteResult, _serialize_comparison

    summary = compute_summary([result], failed_count=0, suite="test")
    rows = [_serialize_comparison(result)]
    sr = SuiteResult(
        suite="test",
        entry_count=1,
        rows=rows,
        failures=[],
        summary=summary,
    )

    json_path = tmp_path / "results.json"
    write_json_report([sr], json_path)

    data = json.loads(json_path.read_text())
    assert "generated_at" in data
    assert "parameters" in data
    assert "suites" in data
    assert len(data["suites"]) == 1

    suite_data = data["suites"][0]
    assert "rows" in suite_data
    assert "summary" in suite_data
    assert len(suite_data["rows"]) == 1

    entry = suite_data["rows"][0]
    assert "entry_id" in entry
    assert "corridor" in entry
    assert "formantpath" in entry
    assert "drift" in entry
