"""Saved acoustic kernels against public DSP oracles and the bare WASM module."""

from __future__ import annotations

import json
import struct
import subprocess

import numpy as np
import parselmouth
import pytest
import vocal_analyzer_core as vc
from parselmouth.praat import call

from tests.test_rust_core.replay import REPO
from tests.test_rust_core.wasm import WASM, wasm_node
from vocal_analyzer.engine.audio import load_audio, preprocess_audio
from vocal_analyzer.engine.saved_stage2 import stage2

pytestmark = pytest.mark.xdist_group("rust-core-wasm")


def _voiced() -> np.ndarray:
    t = np.arange(16000) / 16000
    phase = 2 * np.pi * 175 * t + 1.75 * np.sin(12 * np.pi * t)
    return (0.4 * np.sin(phase) + 0.2 * np.sin(2 * phase) + 0.1 * np.sin(5 * phase)) * (
        1 + 0.12 * np.cos(16 * np.pi * t)
    )


def _frication(rate: int) -> np.ndarray:
    t = np.arange(rate // 5) / rate
    x = 0.5 * np.sin(12000 * np.pi * t) + 0.15 * np.sin(9600 * np.pi * t)
    if rate > 16000:
        x += 0.8 * np.sin(19600 * np.pi * t)
    return x


def test_shimmer_tracks_alternating_troughs_with_constant_peaks() -> None:
    cycles = np.zeros((99, 160))
    # Keep each trough inside its pulse window, away from the midpoint.
    cycles[:, 40] = 1
    cycles[::2, 100] = -0.5
    cycles[1::2, 100] = -0.8
    result = vc.perturbation(cycles.ravel(), 16000, np.full(99, 100.0), 0.005, 0.01)
    # Peak-to-peak amplitudes alternate between 1.5 and 1.8, a change of 0.3 / 1.65.
    assert result["shimmer_local_percent"] == 18.182


@pytest.mark.parametrize(("std", "expected"), [(0.0, 0.0), (0.03, 3.248)])
def test_shimmer_of_fractional_period_pulses(std: float, expected: float) -> None:
    phase = np.arange(64000) * 175 / 16000
    t = phase % 1 - 0.5
    # Independent gains give a mean absolute change of 3.248% of their mean.
    gains = 1 + np.random.default_rng(42).normal(0, std, 700)
    samples = np.cos(14 * np.pi * t) * np.exp(-100 * t**2) * gains[phase.astype(int)]
    result = vc.perturbation(samples, 16000, np.full(400, 175.0), 0.005, 0.01)
    assert result["shimmer_local_percent"] == pytest.approx(expected, abs=0.02)


@pytest.mark.parametrize(
    ("speech", "jitter_bound", "shimmer_bound"),
    [
        pytest.param(False, 0.01, 0.02, id="modulated-vowel"),
        # On speech, clean-room peak-to-peak cycle amplitude differs from
        # Praat's windowed RMS by 0.589 points (jitter differs by 0.074 points).
        pytest.param(True, 0.1, 0.6, id="speech"),
    ],
)
def test_local_variation_against_parselmouth(
    speech: bool, jitter_bound: float, shimmer_bound: float
) -> None:
    sound = (
        preprocess_audio(load_audio(REPO / "web/app/sample/sample.wav"))
        if speech
        else parselmouth.Sound(_voiced(), 16000)
    )
    pitch = sound.to_pitch()
    f0 = pitch.selected_array["frequency"]
    if speech:
        assert np.count_nonzero((f0[:-1] == 0) & (f0[1:] > 0)) > 1
    pulses = call(sound, "To PointProcess (periodic, cc)", 75, 600)
    jitter = call(pulses, "Get jitter (local)", 0, 0, 0.0001, 0.02, 1.3)
    shimmer = call([sound, pulses], "Get shimmer (local)", 0, 0, 0.0001, 0.02, 1.3, 1.6)
    result = vc.perturbation(sound.values[0], 16000, f0, pitch.x1, pitch.dx)
    assert result["jitter_local_percent"] == pytest.approx(round(jitter * 100, 3), abs=jitter_bound)
    assert result["shimmer_local_percent"] == pytest.approx(
        round(shimmer * 100, 3), abs=shimmer_bound
    )


_POLES = {"formants": [[500], [1500], [3000]], "bandwidths": [[60], [90], [110]]}


def test_corrected_harmonics_on_a_known_spectrum() -> None:
    t = np.arange(16000) / 16000
    x = (
        0.4 * np.sin(250 * np.pi * t)
        + 0.2 * np.sin(500 * np.pi * t)
        + 0.1 * np.sin(6000 * np.pi * t)
    )
    assert stage2("harmonics", x, rate=16000, pitch=125, **_POLES) == {
        "raw_h1_h2_db": 6.02,
        "corrected_h1_h2_db": 8.12,
        "h1_a3_db": 2.9,
        "preferred_metric": "h1_a3",
        "raw_h1_h2_suppressed_at_high_f0": False,
    }


def test_source_rate_moments_include_the_high_peak() -> None:
    result = vc.sibilant_batch(_frication(16000), [], _frication(44100), 44100)
    assert result["wide"] == {
        "center_of_gravity_hz": 8635.7,
        "spread_hz": 1793.7,
        "skewness": -0.919,
        "kurtosis": 1.918,
        "peak_freq_hz": 9804.4,
        "frame_count": 18,
        "segment_count": 1,
        "total_duration_s": 0.195,
    }


def _bits(value: object) -> object:
    if isinstance(value, dict):
        return {key: _bits(v) for key, v in value.items()}
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return struct.pack("<d", value).hex()
    return value


_LOAD_CORE = """
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import {loadVocalCore} from './web/vocal-core/vocal-core.ts';
const core = await loadVocalCore(await WebAssembly.compile(readFileSync(process.argv[1])));
"""


@pytest.mark.requires_node
def test_batch_recovers_after_failed_reservation() -> None:
    script = (
        _LOAD_CORE
        + """
const pcm = Float64Array.of(1, 0, 0, 0, 0, 0, 0, 0);
// Fail the second reservation at wasm32's slice size limit without allocating 2 GiB in JS.
const oversized = {length: 2 ** 28};
assert.throws(() => core.perturbation(pcm, 16000, oversized, 0.005, 0.01),
              {name: 'RangeError', message: 'Cannot allocate batch input.'});
assert.deepEqual(core.liveAllocations(), {count: 0, bytes: 0});
const result = core.perturbation(pcm, 16000, Float64Array.of(2000), 0.005, 0.01);
assert.equal(result.jitter_local_percent, null);
assert.deepEqual(core.liveAllocations(), {count: 0, bytes: 0});
"""
    )
    subprocess.run(
        [wasm_node(), "--input-type=module", "-e", script, str(WASM)], cwd=REPO, check=True
    )


@pytest.mark.requires_node
def test_batch_wasm_bit_identity_and_release() -> None:
    node = wasm_node()
    voice, narrow, source = _voiced(), _frication(16000), _frication(44100)
    native = {
        "p": vc.perturbation(voice, 16000, np.full(100, 175.0), 0.005, 0.01),
        "h": stage2("harmonics", voice, rate=16000, pitch=175, **_POLES),
        "raw": stage2("harmonics", voice, rate=16000, pitch=180, formants=[], bandwidths=[]),
        "s": vc.sibilant_batch(narrow, [0.025], source, 44100),
        "gated": vc.sibilant_batch(narrow, [], source, 44100, [0.05, 0.12]),
        "low": vc.sibilant_batch(narrow, [], narrow, 16000),
    }
    script = (
        _LOAD_CORE
        + """
const {samples, poles} = JSON.parse(readFileSync(0, 'utf8'));
const [voice, narrow, source] = samples.map(x => new Float64Array(x));
const harmonics = (pitch, fit) => JSON.parse(core.savedStage2Json(
  JSON.stringify({action: 'harmonics', rate: 16000, pitch, ...fit}), voice));
const empty = new Float64Array();
const pitch = new Float64Array(100).fill(175);
let result;
for (let i = 0; i < 3; i++) {
  result = {
    p: core.perturbation(voice, 16000, pitch, 0.005, 0.01),
    h: harmonics(175, poles),
    raw: harmonics(180, {formants: [], bandwidths: []}),
    s: core.sibilantBatch(narrow, Float64Array.of(0.025), source, 44100),
    gated: core.sibilantBatch(narrow, empty, source, 44100, Float64Array.of(0.05,0.12)),
    low: core.sibilantBatch(narrow, empty, narrow, 16000),
  };
  assert.deepEqual(core.liveAllocations(), {count: 0, bytes: 0});
}
console.log(JSON.stringify(result, (_, v) => typeof v === 'number'
    ? Buffer.from(Float64Array.of(v).buffer).toString('hex') : v));
"""
    )
    run = subprocess.run(
        [node, "--input-type=module", "-e", script, str(WASM)],
        input=json.dumps(
            {"samples": [x.tolist() for x in (voice, narrow, source)], "poles": _POLES}
        ),
        cwd=REPO,
        check=True,
        text=True,
        capture_output=True,
    )
    assert json.loads(run.stdout) == _bits(native)
