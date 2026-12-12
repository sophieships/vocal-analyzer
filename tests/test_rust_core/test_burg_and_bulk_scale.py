"""Saved Burg and harmonic-envelope measurements on the public sample."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import parselmouth
import pytest
import vocal_analyzer_core as core

from tests.test_rust_core.replay import REPO
from vocal_analyzer.engine.pitch import extract_pitch_frame_track
from vocal_analyzer.engine.resonance_scale import (
    fit_resonance_scale,
    packaged_templates,
    voiced_harmonic_frames,
)

SAMPLE = REPO / "web/app/sample/sample.wav"


@pytest.mark.parametrize(("ceiling", "count"), [(5000, 5), (5250, 4), (5500, 5)])
def test_burg_matches_praat_centers_and_typical_poles(ceiling: int, count: int) -> None:
    sound = parselmouth.Sound(str(SAMPLE))
    # Avoid half-sample ties where the oracle rounds differently on hosts with FMA.
    if ceiling == 5000:
        sound = parselmouth.Sound(sound.values[:, :-1], 16000)
    expected = sound.to_formant_burg(0.01, count, ceiling, 0.025, 50.0)
    frames = core.burg_formants(sound.values[0], 16000, ceiling, count)
    np.testing.assert_allclose(frames[:, 0], expected.xs(), atol=1e-12, rtol=0)
    for offset, read in [(1, expected.get_value_at_time), (6, expected.get_bandwidth_at_time)]:
        values = [[read(i, t) for i in range(1, count + 1)] for t in expected.xs()]
        # The finite low-pass changes individual pole assignments near the ceiling.
        error = np.abs(frames[:, offset : offset + count] - np.nan_to_num(values))
        assert np.all(np.median(error, axis=0) < (6 if offset == 1 else 12))
        assert not frames[:, offset + count : offset + 5].any()


@pytest.mark.parametrize("rate", [16000, 44100])
def test_scale_matches_saved_measurement_and_bootstrap_interval(rate: int) -> None:
    sound = parselmouth.Sound(str(SAMPLE))
    track = extract_pitch_frame_track(sound, time_step=0.01)
    if rate != 16000:
        sound = sound.resample(rate, 50)
    frames, voiced_s = voiced_harmonic_frames(sound, track)
    expected = fit_resonance_scale(frames, packaged_templates(), voiced_s=voiced_s)
    assert not isinstance(expected, str)
    measured = core.resonance_scale_batch(
        sound.values[0], rate, track.times_s, track.frequencies_hz
    )
    assert measured == expected.to_dict()


def test_scale_caps_the_fit_but_counts_all_usable_frames() -> None:
    sound = parselmouth.Sound(str(SAMPLE))
    track = extract_pitch_frame_track(sound, time_step=0.01)
    samples = np.tile(sound.values[0, :160000], 11)
    pitch = np.tile(track.frequencies_hz[track.times_s < 10], 11)
    times = np.arange(len(pitch)) * 0.01 + track.times_s[0]
    measured = core.resonance_scale_batch(samples, 16000, times, pitch)
    assert isinstance(measured, dict)
    assert measured["voiced_s"] == 67.10
    assert measured["scale"] == 1.1022
    assert measured["interval_low"] == 1.0974
    assert measured["interval_high"] == 1.1062


def test_scale_withholding_and_invalid_track() -> None:
    samples = np.zeros(64000)
    times = np.arange(400) * 0.01
    pitch = np.full_like(times, 160)
    assert core.resonance_scale_batch(samples, 8000, times, pitch) == "sample_rate_below_16khz"
    assert core.resonance_scale_batch(samples, 16000, times, pitch) == "too_little_sound_variety"
    pitch[100:] = np.nan
    assert core.resonance_scale_batch(samples, 16000, times, pitch) == "too_few_voiced_frames"
    with pytest.raises(ValueError, match="pitch"):
        core.resonance_scale_batch(samples, 16000, times, pitch[:-1])


@pytest.mark.parametrize("rate", [16000, 48000])
def test_saved_rejects_nonfinite_pcm_even_outside_voiced_frames(rate: int) -> None:
    samples = np.zeros(rate)
    samples[-1] = np.nan
    with pytest.raises(ValueError, match="finite PCM"):
        core.burg_formants(samples, rate)
    with pytest.raises(ValueError, match="finite PCM"):
        core.resonance_scale_batch(samples, rate, [0.1], [160.0])


def test_scale_rejects_nonfinite_pitch_time() -> None:
    with pytest.raises(ValueError, match="pitch"):
        core.resonance_scale_batch(np.zeros(16000), 16000, [0.1, np.nan], [160.0, 160.0])


@pytest.mark.requires_node
def test_saved_bit_identity_and_wasm_cleanup(tmp_path: Path) -> None:
    wasm = Path(os.environ.get("VOCAL_CORE_WASM", REPO / "web/vocal-core/vocal_core_wasm.wasm"))
    node = shutil.which("node")
    if not node or not wasm.is_file():
        if os.environ.get("VOCAL_REQUIRE_RUST_CORE") == "1":
            pytest.fail("Node and VOCAL_CORE_WASM are required")
        pytest.skip("Missing Node or WASM module")
    sound = parselmouth.Sound(str(SAMPLE))
    track = extract_pitch_frame_track(sound, time_step=0.01)
    pcm = sound.values[0]
    # Native Burg consumes one slice. WASM must stitch every overlapping block exactly.
    long_pcm = np.tile(sound.resample(48000, 50).values[0], 5)
    long_pcm.astype("<f8").tofile(tmp_path / "long.bin")
    times, f0 = track.times_s, track.frequencies_hz
    np.concatenate([pcm, times, f0]).astype("<f8").tofile(tmp_path / "input.bin")
    script = tmp_path / "saved.mjs"
    script.write_text(
        f"""
import assert from 'node:assert/strict';
import {{readFileSync, writeFileSync}} from 'node:fs';
import {{loadVocalCore}} from '{REPO / "web/vocal-core/vocal-core.ts"}';
const core = await loadVocalCore(await WebAssembly.compile(readFileSync('{wasm.resolve()}')));
const bytes = readFileSync('input.bin');
const data = new Float64Array(bytes.buffer, bytes.byteOffset, bytes.byteLength / 8);
const pcm = data.subarray(0, {len(pcm)});
const times = data.subarray({len(pcm)}, {len(pcm) + len(times)});
const pitch = data.subarray({len(pcm) + len(times)});
const clean = () => assert.deepEqual(core.liveAllocations(), {{count: 0, bytes: 0}});
const frames = core.burgFormants(pcm, 16000);
clean();
const scale = core.resonanceScaleBatch(pcm, 16000, times, pitch);
clean();
const unvoiced = new Float64Array(times.length);
assert.equal(core.resonanceScaleBatch(pcm, 16000, times, unvoiced), 'too_few_voiced_frames');
clean();
assert.throws(() => core.burgFormants(pcm, 0), RangeError);
assert.throws(() => core.resonanceScaleBatch(pcm, 16000, pitch, pitch), RangeError);
clean();
const huge = {{length: 2 ** 27}};
assert.throws(() => core.resonanceScaleBatch(pcm, 16000, huge, huge), /Insufficient memory/);
clean();
const audio = readFileSync('long.bin');
const longPcm = new Float64Array(audio.buffer, audio.byteOffset, audio.byteLength / 8);
writeFileSync('blocked.bin', core.burgFormants(longPcm, 48000));
clean();
writeFileSync('burg.bin', frames);
console.log(JSON.stringify(scale));
""",
        encoding="utf-8",
    )
    out = subprocess.check_output([node, str(script)], cwd=tmp_path, text=True)
    assert (tmp_path / "blocked.bin").read_bytes() == core.burg_formants(long_pcm, 48000).tobytes()
    assert (tmp_path / "burg.bin").read_bytes() == core.burg_formants(pcm, 16000).tobytes()
    assert json.loads(out) == core.resonance_scale_batch(pcm, 16000, times, f0)
