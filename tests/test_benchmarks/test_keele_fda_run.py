"""The KEELE and FDA run: align each recording, pool by sex and write the aggregate JSON.

The cohorts differ in size and in accuracy: in each corpus the male recording's reference
is 120 Hz while its voice is at 240 Hz, so every mutually voiced male frame is an octave
off (a gross pitch error), and the female recordings match their references.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

from benchmarks import keele_fda as run
from benchmarks.validation.keele_fda import SAMPLE_RATE_HZ, FdaRecording, Recording
from benchmarks.validation.reference_tracks import Track
from tests.helpers.streaming_audio import harmonic_complex


def _voice(f0_hz: float) -> np.ndarray:
    return harmonic_complex(
        frequency_hz=f0_hz,
        sample_rate_hz=SAMPLE_RATE_HZ,
        duration_s=1.0,
        amplitudes=[0.3 / k for k in range(1, 8)],
    ).samples


def _keele(identifier: str, sex: str, reference_hz: float, voice_hz: float) -> Recording:
    times = np.arange(0.0, 1.0, 0.01)
    reference = np.full(times.shape, reference_hz)
    reference[40:45] = -1.0
    voice = _voice(voice_hz)
    return Recording(identifier, identifier[:2], sex, voice, voice, Track(times, reference))


def _fda(
    identifier: str, speaker: str, sex: str, reference_hz: float, voice_hz: float
) -> FdaRecording:
    contour = Track(np.array([0.1, 0.9]), np.array([reference_hz, reference_hz]))
    return FdaRecording(identifier, speaker, sex, _voice(voice_hz), [contour])


def test_the_run_pools_each_corpus_by_sex_and_writes_the_aggregate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        run,
        "keele_recordings",
        lambda _: [
            _keele("f1nw0000", "f", 220.0, 220.0),
            _keele("f3nw0000", "f", 220.0, 220.0),
            _keele("m1nw0000", "m", 120.0, 240.0),
        ],
    )
    monkeypatch.setattr(
        run,
        "fda_recordings",
        lambda _: [
            _fda("rl001", "rl", "m", 120.0, 240.0),
            _fda("sb001", "sb", "f", 220.0, 220.0),
            _fda("sb002", "sb", "f", 220.0, 220.0),
        ],
    )
    output = tmp_path / "keele-fda.json"
    monkeypatch.setattr(
        sys, "argv", ["keele_fda", "--cache", str(tmp_path), "--output", str(output)]
    )

    run.main()

    result = json.loads(output.read_text())
    keele = result["keele"]
    assert [keele[group]["recordings"] for group in ("all", "female", "male")] == [3, 2, 1]
    assert [keele[group]["speakers"] for group in ("all", "female", "male")] == [3, 2, 1]
    # Five frames per recording carry the speech-only uncertainty code.
    assert [
        keele[group]["uncertainty"]["periodic_speech_only"]["frames"]
        for group in ("all", "female", "male")
    ] == [15, 10, 5]
    assert keele["female"]["metrics"]["mutually_voiced_frames"] > 160
    assert keele["female"]["metrics"]["gross_pitch_error_rate"] == 0.0
    assert keele["male"]["metrics"]["mutually_voiced_frames"] > 80
    assert keele["male"]["metrics"]["gross_pitch_error_rate"] == 1.0
    fda = result["fda"]
    assert [fda[group]["recordings"] for group in ("all", "female", "male")] == [3, 2, 1]
    assert [fda[group]["speakers"] for group in ("all", "female", "male")] == [2, 1, 1]
    assert "uncertainty" not in fda["all"]
    assert fda["female"]["metrics"]["gross_pitch_error_rate"] == 0.0
    assert fda["male"]["metrics"]["gross_pitch_error_rate"] == 1.0
    assert result["high_passages"] == []
