"""Parity tests for vocal-core's harmonic-envelope resonance_scale kernel."""

from __future__ import annotations

import subprocess
import sys

import numpy as np
import parselmouth
import vocal_analyzer_core

from tests.test_rust_core.replay import REPO
from vocal_analyzer.engine import resonance_scale as py_rs
from vocal_analyzer.engine.pitch import extract_pitch_frame_track
from vocal_analyzer.engine.resonance_scale_curve import curve_shape as py_curve_shape

SAMPLE_WAV = REPO / "web/app/sample/sample.wav"
GEN_SCRIPT = REPO / "scripts/generate_resonance_scale_templates_rust.py"


def test_packaged_templates_match_python_bit_for_bit() -> None:
    rust_templates = vocal_analyzer_core.resonance_scale_templates()
    py_templates = py_rs.packaged_templates()
    assert rust_templates.shape == py_templates.shape
    assert rust_templates.dtype == np.float32
    assert np.array_equal(rust_templates, py_templates)


def test_template_generator_check_passes() -> None:
    result = subprocess.run(
        [sys.executable, str(GEN_SCRIPT), "--check"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_curve_shape_matches_python() -> None:
    rng = np.random.default_rng(42)
    for _ in range(25):
        curve = rng.uniform(1.0, 20.0, size=len(py_rs.SHIFTS))
        expected = py_curve_shape(curve)
        margin, depth, competitor = vocal_analyzer_core.resonance_scale_curve_shape(curve)
        assert competitor == expected.competitor
        assert abs(depth - expected.depth) < 1e-12
        assert abs(margin - expected.margin) < 1e-12


def test_frame_costs_and_shift_match_python_on_sample() -> None:
    sound = py_rs.preprocess_audio(parselmouth.Sound(str(SAMPLE_WAV)))
    track = extract_pitch_frame_track(sound, time_step=py_rs.HOP_S)
    rate = float(sound.sampling_frequency)
    samples = np.asarray(sound.values, dtype=np.float64).mean(axis=0)
    f0_hz = np.asarray(track.frequencies_hz, dtype=np.float64)
    times_s = np.asarray(track.times_s, dtype=np.float64)
    usable = py_rs._usable_frames(samples, rate, f0_hz, times_s)
    assert len(usable) >= py_rs.MIN_FRAMES

    py_frames = py_rs.harmonic_frames(samples, rate, f0_hz, times_s, usable)
    py_costs, py_best = py_rs.frame_costs(py_frames, py_rs.packaged_templates())

    rs_costs, rs_best = vocal_analyzer_core.resonance_scale_frame_costs(
        samples, rate, f0_hz[usable], times_s[usable]
    )
    assert rs_costs.shape == py_costs.shape
    assert rs_best.shape == py_best.shape
    # Python computes frame_costs in float32 while Rust uses scalar float64.
    assert float(np.max(np.abs(rs_costs - py_costs))) < 2e-3
    py_shift = py_rs.estimate_shift(py_costs.sum(0))
    rs_shift = py_rs.estimate_shift(rs_costs.sum(0))
    assert abs(rs_shift - py_shift) < 0.01
    assert abs(py_rs.scale_of(rs_shift) - py_rs.scale_of(py_shift)) < 0.0005


def test_frame_costs_rejects_non_finite_timestamps_without_panicking() -> None:
    samples = np.zeros(800, dtype=np.float64)
    costs, best = vocal_analyzer_core.resonance_scale_frame_costs(
        samples, 16_000.0, [160.0, 160.0, 160.0], [float("inf"), float("-inf"), float("nan")]
    )
    assert costs.shape == (0, len(py_rs.SHIFTS))
    assert best.shape == (0, len(py_rs.SHIFTS))
