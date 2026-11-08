from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import parselmouth
import pytest

from benchmarks.validation import arctic_egg


@pytest.fixture
def reference_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "reference.json"
    monkeypatch.setattr(arctic_egg, "REFERENCE_PATH", path)
    arctic_egg.load_reference.cache_clear()
    yield path
    arctic_egg.load_reference.cache_clear()


def _write_reference(path: Path, utterances: dict[str, list[float | None]]) -> None:
    path.write_text(
        json.dumps(
            {
                "method": {},
                "speakers": {"slt": {"acoustic_delay_s": 0.0007}},
                "utterances": {
                    key: {
                        "original_sha256": "0" * 64,
                        "alignment_lag_s": 0.0,
                        "alignment_correlation": 0.99,
                        "f0_hz": track,
                    }
                    for key, track in utterances.items()
                },
            }
        )
    )


def test_tracks_round_trip_with_masked_frames() -> None:
    encoded = arctic_egg.encode_track(np.array([120.123, 0.0, np.nan]))

    assert encoded == [120.12, 0.0, None]
    decoded = arctic_egg.decode_track(encoded)
    assert decoded[:2].tolist() == [120.12, 0.0]
    assert np.isnan(decoded[2])


def test_frame_times_cover_the_recording_on_a_10ms_grid() -> None:
    assert arctic_egg.frame_times(0.035).tolist() == pytest.approx([0.0, 0.01, 0.02, 0.03])


def test_score_track_drops_masked_frames() -> None:
    reference = np.array([100.0, np.nan, 0.0, 200.0])
    estimated = np.array([100.0, 300.0, 0.0, 100.0])

    metrics = arctic_egg.score_track(reference, estimated)

    assert metrics["frame_count"] == 3
    assert metrics["masked_frames"] == 1
    assert metrics["vuv_agreement"] == 1.0
    assert metrics["gross_pitch_error_rate"] == 0.5
    assert metrics["octave_error_rate"] == 0.5


def test_expected_values_use_voiced_unmasked_frames(reference_file: Path) -> None:
    _write_reference(reference_file, {"slt/arctic_a0001": [0.0, 100.0, 110.0, None, 126.0]})

    values = arctic_egg.expected_values(arctic_egg.ArcticEggAnchor("slt", "arctic_a0001"))

    assert values == {"pitch": {"mean": 112.0, "median": 110.0}}


def test_evaluation_scores_the_analyzer_against_the_reference(
    reference_file: Path, tmp_path: Path
) -> None:
    rate = 16_000
    times = np.arange(int(1.0 * rate)) / rate
    tone = np.where((times >= 0.3) & (times < 0.7), 0.5 * np.sin(2 * np.pi * 150 * times), 0.0)
    audio_path = tmp_path / "tone.wav"
    parselmouth.Sound(tone, sampling_frequency=rate).save(
        str(audio_path), parselmouth.SoundFileFormat.WAV
    )
    track: list[float | None] = [0.0] * 101
    for frame in range(32, 69):
        track[frame] = 150.0
    track[30] = track[31] = track[69] = track[70] = None
    _write_reference(reference_file, {"slt/arctic_a0001": track})

    payload = arctic_egg.evaluate_reference_pitch(audio_path, {"reference_key": "slt/arctic_a0001"})

    metrics = payload["metrics"]
    assert metrics["masked_frames"] == 4
    assert metrics["frame_count"] == 97
    assert metrics["gross_pitch_error_rate"] == 0.0
    assert metrics["fine_pitch_mae_hz"] < 1.0
    assert metrics["vuv_agreement"] > 0.95
