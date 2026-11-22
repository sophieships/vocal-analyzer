"""The KEELE and FDA run: align each recording, pool by sex and write the aggregate JSON."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

from benchmarks import keele_fda as run
from benchmarks.validation.keele_fda import SAMPLE_RATE_HZ, FdaRecording, Recording
from benchmarks.validation.reference_tracks import Track


def _voice(f0_hz: float, seconds: float = 1.0) -> np.ndarray:
    t = np.arange(round(seconds * SAMPLE_RATE_HZ)) / SAMPLE_RATE_HZ
    return sum(0.3 / k * np.sin(2 * np.pi * k * f0_hz * t) for k in range(1, 8))


def _keele(identifier: str, sex: str, f0_hz: float) -> Recording:
    times = np.arange(0.0, 1.0, 0.01)
    reference = np.full(times.shape, f0_hz)
    reference[40:45] = -1.0
    voice = _voice(f0_hz)
    return Recording(identifier, identifier[:2], sex, voice, voice, Track(times, reference))


def _fda(identifier: str, sex: str, f0_hz: float) -> FdaRecording:
    contour = Track(np.array([0.1, 0.9]), np.array([f0_hz, f0_hz]))
    return FdaRecording(identifier, identifier[:3], sex, _voice(f0_hz), [contour])


def test_the_run_pools_each_corpus_by_sex_and_writes_the_aggregate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        run,
        "keele_recordings",
        lambda _: [_keele("f1nw0000", "f", 220.0), _keele("m1nw0000", "m", 120.0)],
    )
    monkeypatch.setattr(
        run, "fda_recordings", lambda _: [_fda("rl001", "m", 120.0), _fda("sb001", "f", 220.0)]
    )
    output = tmp_path / "keele-fda.json"
    monkeypatch.setattr(
        sys, "argv", ["keele_fda", "--cache", str(tmp_path), "--output", str(output)]
    )

    run.main()

    result = json.loads(output.read_text())
    assert set(result["archive_sha256"]) == {"KEELE.zip", "fda_eval.tar.gz"}
    keele = result["keele"]
    assert [keele[group]["recordings"] for group in ("all", "female", "male")] == [2, 1, 1]
    assert keele["all"]["uncertainty"]["periodic_speech_only"]["frames"] == 10
    female = keele["female"]["metrics"]
    assert female["mutually_voiced_frames"] > 80
    assert female["gross_pitch_error_rate"] == 0.0
    fda = result["fda"]
    assert [fda[group]["speakers"] for group in ("all", "female", "male")] == [2, 1, 1]
    assert "uncertainty" not in fda["all"]
    assert fda["male"]["metrics"]["gross_pitch_error_rate"] == 0.0
    assert result["high_passages"] == []
