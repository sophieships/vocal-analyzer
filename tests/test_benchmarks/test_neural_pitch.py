"""Tests for the neural pitch benchmark harness (#1279)."""

from __future__ import annotations

import argparse
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import parselmouth
import pytest

from benchmarks import neural_pitch
from benchmarks.neural_pitch import Segment
from benchmarks.validation.reference_tracks import Track, nearest_frame_values

SAMPLE_RATE = 16_000


def _harmonic_tone(f0_hz: float, seconds: float = 1.5) -> parselmouth.Sound:
    t = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    values = sum(np.sin(2 * np.pi * f0_hz * k * t) / k for k in range(1, 8))
    return parselmouth.Sound(0.3 * values / np.max(np.abs(values)), SAMPLE_RATE)


def test_nearest_frame_values_takes_the_nearest_centre_and_drops_far_targets() -> None:
    source = Track(np.array([0.0, 0.016, 0.032]), np.array([100.0, 200.0, 300.0]))

    sampled = nearest_frame_values(source, np.array([0.0, 0.01, 0.02, 0.05]))

    # 0.05 s is 18 ms from the last centre, beyond half the 16 ms hop.
    assert sampled.tolist() == [100.0, 200.0, 200.0, 0.0]


def test_agreement_labels_keep_agreed_frames_and_mark_disagreement_ambiguous() -> None:
    ac = np.array([200.0, 200.0, 200.0, 0.0, 200.0, np.nan])
    cc = np.array([201.0, 400.0, 0.0, 0.0, 206.0, 0.0])

    labels = neural_pitch.agreement_labels(ac, cc, tolerance_cents=50.0)

    # 200 vs 201 Hz is 8.6 cents (agreed); 200 vs 206 Hz is 51.2 cents (ambiguous);
    # an octave split or one-sided voicing is ambiguous; both unvoiced is 0.
    assert labels[0] == 200.0
    assert np.isnan(labels[1])
    assert np.isnan(labels[2])
    assert labels[3] == 0.0
    assert np.isnan(labels[4])
    assert labels[5] == 0.0


def test_labelled_frame_metrics_skip_ambiguous_frames_and_count_octave_errors() -> None:
    labels = np.array([200.0, 200.0, np.nan, 0.0, 200.0])
    estimated = np.array([200.0, 400.0, 100.0, 0.0, 0.0])

    metrics = neural_pitch.labelled_frame_metrics(labels, estimated)

    assert metrics["ambiguous_frames"] == 1
    assert metrics["frame_count"] == 4
    assert metrics["mutually_voiced_frames"] == 2
    assert metrics["octave_error_rate"] == 0.5
    assert metrics["missing_rate"] == 0.333333
    assert metrics["vuv_agreement"] == 0.75


def test_wide_reference_labels_read_a_280_hz_tone_at_280_hz() -> None:
    labels = neural_pitch.wide_reference_labels(_harmonic_tone(280.0))

    voiced = labels.hz[np.isfinite(labels.hz) & (labels.hz > 0)]
    assert voiced.size > 100
    assert np.median(voiced) == pytest.approx(280.0, rel=0.01)


def test_verify_model_file_refuses_a_different_hash(tmp_path: Path) -> None:
    model = tmp_path / "model.onnx"
    model.write_bytes(b"abc")

    neural_pitch.verify_model_file(
        model, "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )
    with pytest.raises(RuntimeError, match="sha256"):
        neural_pitch.verify_model_file(model, "0" * 64)


class _DoublingDetector:
    """Stands in for SwiftF0: reports twice the true pitch at full confidence."""

    def __init__(self, f0_hz: float) -> None:
        self.f0_hz = f0_hz

    def detect(self, audio: np.ndarray, sample_rate: int) -> SimpleNamespace:
        frames = len(audio) // 256
        return SimpleNamespace(
            timestamps=np.arange(frames) * 256 / sample_rate,
            pitch_hz=np.full(frames, 2 * self.f0_hz),
            confidence=np.ones(frames),
        )


def test_evaluate_take_scores_both_methods_on_the_same_labelled_frames(tmp_path: Path) -> None:
    path = tmp_path / "take.wav"
    _harmonic_tone(150.0).save(str(path), "WAV")

    result = neural_pitch.evaluate_take(
        "take",
        path,
        _DoublingDetector(150.0),
        runs=2,
        segments=[Segment("take", "middle", 0.5, 1.0), Segment("other", "skip", 0.0, 1.0)],
        tolerance_cents=50.0,
    )

    baseline, candidate = result["metrics"]["baseline"], result["metrics"]["candidate"]
    assert baseline["frame_count"] == candidate["frame_count"]
    assert baseline["octave_error_rate"] == 0.0
    assert candidate["octave_error_rate"] == 1.0
    assert result["timing"]["candidate"]["runs"] == 2
    assert [segment["label"] for segment in result["segments"]] == ["middle"]
    middle = result["segments"][0]["frames"][10]
    assert middle["candidate"] == 300.0
    # The hybrid keeps the baseline's voicing but takes the doubling detector's octave.
    assert (
        result["metrics"]["hybrid"]["mutually_voiced_frames"] == baseline["mutually_voiced_frames"]
    )
    assert result["metrics"]["hybrid"]["octave_error_rate"] == 1.0
    assert middle["hybrid"] == pytest.approx(300.0, rel=0.01)
    assert middle["label_hz"] == pytest.approx(150.0, rel=0.01)


def test_parse_segment_reads_take_label_and_window() -> None:
    assert neural_pitch._parse_segment("b164ecde:glide:142.5-146") == Segment(
        "b164ecde", "glide", 142.5, 146.0
    )
    with pytest.raises(argparse.ArgumentTypeError):
        neural_pitch._parse_segment("b164ecde:142-146")


def test_pinned_swift_f0_tracks_a_220_hz_tone() -> None:
    pytest.importorskip("swift_f0", reason="needs the pitch-bench dependency group")
    detector = neural_pitch.load_candidate(threads=1)
    sound = _harmonic_tone(220.0)

    result = detector.detect(sound.values[0].astype(np.float32), SAMPLE_RATE)

    voiced = result.pitch_hz[result.confidence >= neural_pitch.SWIFT_F0_VOICED_CONFIDENCE]
    assert voiced.size > 50
    assert np.median(voiced) == pytest.approx(220.0, rel=0.02)
