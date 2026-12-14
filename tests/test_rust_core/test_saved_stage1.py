"""Replay the saved numeric ABI in Node, including all candidate decisions."""

import json
import subprocess
from pathlib import Path

import numpy as np
import parselmouth
import pytest
import vocal_analyzer_core as core

from tests.helpers.streaming_audio import vowel_like_harmonic
from tests.test_rust_core.replay import REPO
from tests.test_rust_core.wasm import WASM, wasm_node
from vocal_analyzer.engine.pitch import extract_pitch_frame_track
from vocal_analyzer.engine.saved import burg, measure


@pytest.mark.parametrize("rate", [16000, 48000])
def test_validation_precedes_resampling(rate):
    x = np.zeros(rate)
    assert not core.preprocess_saved_audio(x, rate, False).size
    for bad, message in [
        (x[:0], "empty"),
        (x[:-1], "too short"),
        (np.array([np.nan]), "non-finite"),
    ]:
        with pytest.raises(ValueError, match=message):
            core.preprocess_saved_audio(bad, rate, True)


def test_rejects_invalid_clipping_counters_before_continuing_a_run():
    with pytest.raises(ValueError, match="invalid rail state"):
        core.saved_measure("clipping", [1.0], [2**64, 0, 0, 1], [16000, 0, 1])


def test_rejects_unordered_and_nonfinite_frame_times():
    with pytest.raises(ValueError, match="sorted finite"):
        core.score_ceiling(np.zeros(16000), 16000, 5500, 5, [0.8, 0.2])
    with pytest.raises(ValueError, match="sorted finite"):
        core.saved_measure("pitch_summary", [100, 120], [0.0, np.nan], [])


def test_preprocess_preserves_midpoint_phase_and_rejects_aliases_across_blocks():
    t = np.arange(90 * 48000) / 48000
    low = np.sin(2 * np.pi * 440 * t)
    raw = low + np.sin(2 * np.pi * 11980 * t)
    filtered = core.preprocess_saved_audio(raw, 48000, True)
    assert filtered.shape == (1_440_000,)
    np.testing.assert_allclose(filtered[512:-512], low[1::3][512:-512], atol=0.0002)


def test_centered_impulse_keeps_the_whole_recording_cutoff_at_44100_hz():
    # Odd input and output lengths align the impulse with an output sample.
    raw = np.zeros(71 * 44100 + 3)
    raw[1_565_551] = 1.0
    filtered = core.preprocess_saved_audio(raw, 44100, True)
    assert filtered[568_000] == pytest.approx(0.362811069842, abs=1e-10)


def test_long_take_preserves_the_same_passband_in_a_short_final_block():
    raw = np.zeros(101 * 48000)
    raw[[480_001, 4_704_001]] = 1.0
    filtered = core.preprocess_saved_audio(raw, 48000, True)
    # Each impulse peak equals the retained fraction of the full spectrum.
    np.testing.assert_allclose(filtered[[160_000, 1_568_000]], 0.333333015442, rtol=0, atol=1e-10)


def test_score_only_matches_materialized_fit_across_block_edges():
    samples = np.random.default_rng(11).normal(size=16 * 16000 + 703)
    times = np.arange(0.005, 16.04, 0.0075)
    fit = burg(parselmouth.Sound(samples, 16000), maximum_formant=5250, max_number_of_formants=5)
    rows = [
        [
            read(i, t)
            for read in (fit.get_value_at_time, fit.get_bandwidth_at_time)
            for i in range(1, 6)
        ]
        for t in times
    ]
    score = core.score_ceiling(samples, 16000, 5250, 5, times)
    np.testing.assert_array_equal(score, measure("score", rows))


@pytest.mark.requires_node
def test_saved_stage1_bit_identity_and_memory(tmp_path: Path):
    node = wasm_node()
    sample = parselmouth.Sound(str(REPO / "web/app/sample/sample.wav"))
    vowel = vowel_like_harmonic(f0_hz=160, duration_s=1).samples
    high = vowel_like_harmonic(f0_hz=430, duration_s=1).samples
    noisy = vowel + np.random.default_rng(1).normal(0, 0.12, len(vowel))
    cases = [sample.values[0][:36000], vowel, high, vowel.clip(-0.03, 0.03), noisy]
    requests = []
    expected = []

    def record(method, inputs, output):
        args = []
        for arg in inputs:
            if isinstance(arg, np.ndarray):
                key = f"input-{len(requests)}-{len(args)}"
                arg.astype("<f8").tofile(tmp_path / key)
                args.append({"file": key})
            else:
                args.append(arg)
        requests.append([method, args])
        expected.append(output.tobytes())

    def compare(name, x=(), y=(), *args):
        arrays = [np.asarray(a, dtype=float).ravel() for a in (x, y, args)]
        out = core.saved_measure(name, *arrays)
        record("savedMeasure", [name, *arrays], out)
        return out

    compare("ceilings")
    raw = np.resize(sample.values[0], 4_200_007)
    record(
        "preprocessSavedAudio", [raw, 48000, True], core.preprocess_saved_audio(raw, 48000, True)
    )
    for x in cases:
        sound = parselmouth.Sound(x, 16000)
        pitch = extract_pitch_frame_track(sound)
        times = compare("pitch_summary", pitch.frequencies_hz, pitch.times_s)[15::3].copy()
        compare("levels", x, times, 16000)
        compare("clipping", x, (), 16000)
        intensity = core.intensity(x, 16000, min_pitch=75.0)
        compare(
            "nuclei",
            intensity["values_db"],
            times,
            intensity["first_time_s"],
            intensity["step_s"],
            len(x) / 16000,
            0.005,
        )
        scores = []
        while len(choice := compare("corridor", scores, (), 5)) == 2:
            order, ceiling = map(int, choice)
            inputs = [x, 16000, ceiling, order, times]
            score = core.score_ceiling(*inputs)
            record("scoreCeiling", inputs, score)
            scores.extend([order, ceiling, *score])
        order, ceiling = map(int, choice[:2])
        frames = core.burg_formants(x, 16000, ceiling, order)
        record("burgFormants", [x, 16000, ceiling, order], frames)
        medians = compare("medians", frames[:, 1:5], (), ceiling)
        compare("dispersion", medians[:4])
        compare("stable", frames[:10, 1:4], (), ceiling)
    compare("classify", [[300, 2400], [730, 1250]], (), 700.0, 1300.0)
    compare(
        "merge",
        [
            [0.0, 0.2, 0.2, 500.0, 1500.0, 2600.0, 0.5, 1],
            [0.1, 0.4, 0.3, 530.0, 1600.0, 2500.0, 0.7, 1],
        ],
    )
    compare("vtl", (), (), 1100.0, 25.0)
    compare("aggregate", [[500.0, 1500.0, 2500.0, 0.8, 0.2], [700.0, 1200.0, 2700.0, 0.5, 0.1]])
    long = np.zeros(120 * 16000)
    long[127900:143900] = vowel
    times = np.arange(0.025, 120, 0.01)
    inputs = [long, 16000, 5500, 5, times]
    record("scoreCeiling", inputs, core.score_ceiling(*inputs))
    (tmp_path / "cases.json").write_text(json.dumps(requests))
    script = tmp_path / "saved.mjs"
    script.write_text(f"""
import assert from 'node:assert/strict';
import {{readFileSync, writeFileSync}} from 'node:fs';
import {{loadVocalCore}} from '{REPO / "web/vocal-core/vocal-core.ts"}';
const mod = await WebAssembly.compile(readFileSync('{WASM}'));
const core = await loadVocalCore(mod);
const clean = c => assert.deepEqual(c.liveAllocations(), {{count: 0, bytes: 0}});
for (const pcm of [[], [0], [NaN]]) {{
  assert.throws(()=>core.preprocessSavedAudio(Float64Array.from(pcm),48000,true), RangeError);
  clean(core);
}}
const cases=JSON.parse(readFileSync('cases.json')).map(([name,args]) => [name,args.map(a=>
  a.file ? new Float64Array(Uint8Array.from(readFileSync(a.file)).buffer) : a)]);
function replay(c, [name,args]) {{
  const result = c[name](...args);
  clean(c);
  return result;
}}
const search = await loadVocalCore(mod);
const long = cases.pop();
writeFileSync(String(cases.length),replay(search,long));
// Less than the 15 MiB input alone, even after additional candidate fits.
const peak = search.memoryBytes();
assert.ok(peak < 12 * 1024 * 1024, String(peak));
for (const hz of [4500,5000,5500,6000,6500]) {{
  long[1][2]=hz;
  replay(search,long);
}}
assert.equal(search.memoryBytes(),peak);
cases.forEach((entry,i)=>writeFileSync(String(i),replay(core,entry)));
const bytes = core.memoryBytes();
cases.forEach(entry=>replay(core,entry));
assert.equal(core.memoryBytes(),bytes);
""")
    subprocess.run([node, str(script)], cwd=tmp_path, check=True)
    for i, data in enumerate(expected):
        assert (tmp_path / str(i)).read_bytes() == data, (i, requests[i][0])
