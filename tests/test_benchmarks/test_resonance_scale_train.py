"""Training the resonance scale templates, and the held-out runs built from LibriSpeech."""

from pathlib import Path

import numpy as np
import pytest

from benchmarks.resonance_scale.frames import SpeakerFrames
from benchmarks.resonance_scale.heldout import runs
from benchmarks.resonance_scale.train import draw_frames, train
from vocal_analyzer.engine.resonance_scale import HarmonicFrames

BINS_PER_OCTAVE = 48
ORIGIN_HZ = 80.0


def envelope_db(position_bins: np.ndarray) -> np.ndarray:
    """A made-up envelope on the 48-bins-per-octave grid from 80 Hz: three resonances."""
    peaks = ((110.0, 14.0), (176.0, 10.0), (212.0, 8.0))
    return sum(
        height * np.exp(-0.5 * ((position_bins - centre) / 6.0) ** 2) for centre, height in peaks
    )


def speaker(shift_bins: float, rng: np.random.Generator) -> HarmonicFrames:
    """Frames of a speaker whose envelope sits ``shift_bins`` above the made-up one, at
    pitches a whole number of quarter bins above 80 Hz, each with its own gain and tilt."""
    f0 = ORIGIN_HZ * 2.0 ** (np.repeat(np.arange(40, 220, 3), 4) / (4 * BINS_PER_OCTAVE))
    harmonic = np.arange(1, 65)
    frequency = f0[:, None] * harmonic
    mask = (frequency >= 150.0) & (frequency <= 5500.0)
    position = BINS_PER_OCTAVE * np.log2(frequency / ORIGIN_HZ) - shift_bins
    gain = rng.uniform(-20.0, 0.0, (len(f0), 1))
    tilt = rng.uniform(-8.0, 0.0, (len(f0), 1)) * np.log(harmonic)
    level = np.where(mask, envelope_db(position) + gain + tilt, 0.0).astype(np.float32)
    return HarmonicFrames(f0, level, mask)


def test_training_recovers_two_speakers_three_bins_either_side_of_their_mean() -> None:
    rng = np.random.default_rng(1)
    frames, labels = draw_frames({"a": speaker(-3.0, rng), "b": speaker(3.0, rng)}, 10_000, 0)

    _, shifts = train(frames, labels, templates=1, iterations=6, seed=0, log=lambda _: None)

    # Speaker order is np.unique order: "a", then "b".
    assert shifts == pytest.approx([-3.0, 3.0], abs=0.15)


def test_drawn_frames_are_capped_per_speaker_and_stay_in_time_order() -> None:
    def frames(f0: list[float]) -> HarmonicFrames:
        mask = np.ones((len(f0), 64), dtype=bool)
        return HarmonicFrames(np.array(f0), np.zeros((len(f0), 64), np.float32), mask)

    drawn, labels = draw_frames(
        {"a": frames([100.0, 101.0, 102.0, 103.0, 104.0]), "b": frames([200.0, 201.0])}, 3, 0
    )

    assert list(labels) == ["a", "a", "a", "b", "b"]
    assert set(drawn.f0_hz[:3]) < {100.0, 101.0, 102.0, 103.0, 104.0}
    assert list(drawn.f0_hz[:3]) == sorted(drawn.f0_hz[:3])
    assert list(drawn.f0_hz[3:]) == [200.0, 201.0]


def test_held_out_runs_use_only_utterances_with_enough_frames_and_never_repeat_one() -> None:
    files = tuple(Path(f"u{i}.flac") for i in range(5))
    file_index = np.repeat(np.arange(5), [150, 50, 120, 200, 100])
    empty = HarmonicFrames(np.zeros(0), np.zeros((0, 64), np.float32), np.zeros((0, 64), bool))
    speakers = {"s1": SpeakerFrames(empty, file_index, files)}

    by_k = runs(speakers, (2, 4), seed=0)

    pairs = by_k[2]["s1"]
    assert len(pairs) == 2
    assert {f.name for run in pairs for f in run} == {"u0.flac", "u2.flac", "u3.flac", "u4.flac"}
    assert len(by_k[4]["s1"]) == 1
