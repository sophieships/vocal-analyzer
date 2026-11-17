"""Tests for the WORLD imposed-F0 generator and its pitch scoring (#1378)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import parselmouth
import pytest

from benchmarks import download
from benchmarks.manifest_world_resynth import WORLD_RESYNTH_MANIFEST
from benchmarks.validation import world_resynth
from benchmarks.validation.synthetic_formants import provenance_path

SAMPLE_RATE = 16_000


def _contour(name: str) -> world_resynth.WorldContour:
    return next(c for c in world_resynth.CONTOURS if c.name == name)


def _harmonic_wav(path: Path, f0_hz: float, seconds: float = 1.0) -> None:
    t = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    values = sum(np.sin(2 * np.pi * f0_hz * k * t) / k for k in range(1, 12))
    sound = parselmouth.Sound(0.3 * values / np.max(np.abs(values)), SAMPLE_RATE)
    sound.save(str(path), parselmouth.SoundFileFormat.WAV)


def _write_imposed(path: Path, times_s: np.ndarray, f0_hz: np.ndarray) -> None:
    provenance_path(path).write_text(
        json.dumps({"imposed_f0": {"times_s": list(times_s), "f0_hz": list(f0_hz)}})
    )


def test_glide_runs_from_start_to_end_across_the_voiced_span_and_stays_zero_outside() -> None:
    times = np.arange(10) * 0.005
    source = np.array([0.0, 0.0, 110.0, 110.0, 0.0, 110.0, 110.0, 110.0, 0.0, 0.0])

    f0 = world_resynth.imposed_f0(_contour("rise-200-320"), times, source)

    # Voiced span is frames 2..7 (25 ms); frame 5 sits at u = 3/5 -> 200 * 1.6 ** 0.6.
    assert f0[[0, 1, 4, 8, 9]].tolist() == [0.0, 0.0, 0.0, 0.0, 0.0]
    assert f0[2] == pytest.approx(200.0)
    assert f0[7] == pytest.approx(320.0)
    assert f0[5] == pytest.approx(265.16, abs=0.01)


def test_voicing_transition_contour_silences_150_ms_of_every_500_ms() -> None:
    times = np.arange(200) * 0.005
    source = np.full(200, 120.0)

    f0 = world_resynth.imposed_f0(_contour("vuv-275"), times, source)

    assert set(f0[:70].tolist()) == {275.0}
    assert set(f0[70:100].tolist()) == {0.0}
    assert set(f0[100:170].tolist()) == {275.0}
    assert set(f0[170:200].tolist()) == {0.0}


def test_note_steps_hold_each_note_for_a_fifth_of_the_span() -> None:
    times = np.arange(101) * 0.01
    source = np.full(101, 100.0)

    f0 = world_resynth.imposed_f0(_contour("steps-220-311"), times, source)

    assert f0[[0, 19, 20, 45, 60, 85, 100]].tolist() == [220, 220, 294, 247, 311, 262, 262]


def test_imposed_f0_refuses_a_source_with_no_voiced_frames() -> None:
    with pytest.raises(ValueError, match="no voiced frames"):
        world_resynth.imposed_f0(_contour("flat-250"), np.arange(5) * 0.005, np.zeros(5))


def test_imposed_pitch_scores_a_matching_tone_clean_and_a_half_reference_as_octave_errors(
    tmp_path: Path,
) -> None:
    audio = tmp_path / "tone.wav"
    _harmonic_wav(audio, 250.0)
    times = np.arange(200) * 0.005

    _write_imposed(audio, times, np.full(200, 250.0))
    matching = world_resynth.evaluate_imposed_pitch(audio)["metrics"]
    _write_imposed(audio, times, np.full(200, 125.0))
    halved = world_resynth.evaluate_imposed_pitch(audio)["metrics"]

    assert matching["octave_error_rate"] == 0.0
    assert matching["fine_pitch_mae_hz"] < 1.0
    assert halved["octave_error_rate"] > 0.95


def test_world_row_materializes_its_named_source_recording(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    entry = next(
        e for e in WORLD_RESYNTH_MANIFEST.entries if e.entry_id == "world-spaa-m-a-flat-250"
    )
    requested: list[tuple[str, str]] = []

    def fake_materialize(manifest: object, source_entry: object) -> Path:
        requested.append((manifest.name, source_entry.entry_id))  # type: ignore[attr-defined]
        return tmp_path / "source.wav"

    monkeypatch.setattr(download, "materialize_entry", fake_materialize)

    assert download._world_source_path(entry) == tmp_path / "source.wav"
    assert requested == [("sustained-vowel", "spaa-male-a")]


def test_generator_imposes_the_contour_and_repeats_byte_for_byte(tmp_path: Path) -> None:
    pytest.importorskip("pyworld")
    source = tmp_path / "source.wav"
    _harmonic_wav(source, 120.0, seconds=1.5)
    entry = next(
        e for e in WORLD_RESYNTH_MANIFEST.entries if e.entry_id == "world-spaa-f-a-flat-300"
    )
    spec = WORLD_RESYNTH_MANIFEST.archive(entry.archive_key)
    first, second = tmp_path / "first.wav", tmp_path / "second.wav"

    world_resynth.materialize_entry(spec, entry, first, source_path=source)
    world_resynth.materialize_entry(spec, entry, second, source_path=source, force=True)

    first_provenance = json.loads(provenance_path(first).read_text())
    second_provenance = json.loads(provenance_path(second).read_text())
    assert first_provenance["audio"]["sha256"] == second_provenance["audio"]["sha256"]
    assert world_resynth.is_entry_materialized(first)
    metrics = world_resynth.evaluate_imposed_pitch(first)["metrics"]
    # The 120 Hz source is resynthesized at the imposed 300 Hz.
    assert metrics["octave_error_rate"] == 0.0
    assert metrics["gross_pitch_error_rate"] == 0.0
    assert metrics["fine_pitch_mae_hz"] < 3.0
