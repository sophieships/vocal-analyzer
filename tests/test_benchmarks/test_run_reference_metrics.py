"""A benchmark row carries pitch accuracy against the entry's reference track."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import parselmouth

from benchmarks import run
from benchmarks.validation import world_resynth
from benchmarks.validation.synthetic_formants import provenance_path
from tests.helpers.streaming_audio import harmonic_complex
from vocal_analyzer.engine.analyzer import AnalysisConfig


def _analyze(path: Path, metadata: dict[str, object]) -> dict[str, object]:
    row, failure = run._analyze_target(
        entry_id="world-tone",
        dataset="world-resynth",
        bucket="regression_baseline",
        speaker_id="synthetic",
        source_kind="derived",
        path=path,
        metadata=metadata,
        config=AnalysisConfig(),
    )
    assert failure is None
    assert row is not None
    return row["result"]


def test_a_row_with_an_imposed_f0_reference_carries_its_pitch_accuracy(tmp_path: Path) -> None:
    audio = harmonic_complex(
        frequency_hz=200.0, duration_s=1.0, amplitudes=(0.4, 0.2, 0.1, 0.05, 0.025)
    )
    path = tmp_path / "tone.wav"
    parselmouth.Sound(audio.samples.astype(np.float64), audio.sample_rate_hz).save(
        str(path), parselmouth.SoundFileFormat.WAV
    )
    provenance_path(path).write_text(
        json.dumps(
            {
                "imposed_f0": {
                    "times_s": [index * 0.005 for index in range(200)],
                    "f0_hz": [200.0] * 200,
                }
            }
        )
    )

    with_reference = _analyze(path, {"reference_source": {"kind": world_resynth.REFERENCE_KIND}})
    without_reference = _analyze(path, {})

    metrics = with_reference["pitch_reference"]["metrics"]
    assert metrics["gross_pitch_error_rate"] < 0.05
    assert metrics["fine_pitch_mae_hz"] < 1.0
    assert "pitch_reference" not in without_reference
