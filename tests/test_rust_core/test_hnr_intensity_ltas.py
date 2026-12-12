"""Black-box acoustic comparisons and native/WebAssembly binary parity."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import parselmouth
import pytest
import vocal_analyzer_core as core

from vocal_analyzer.engine.harmonicity import extract_hnr
from vocal_analyzer.engine.intensity import extract_intensity
from vocal_analyzer.engine.voice_quality import extract_ltas_measures

REPO = Path(__file__).resolve().parents[2]
SAMPLE = REPO / "web/app/sample/sample.wav"
WASM = Path(os.environ.get("VOCAL_CORE_WASM", REPO / "web/vocal-core/vocal_core_wasm.wasm"))


def test_sample_matches_saved_measures_and_intensity_grid() -> None:
    sound = parselmouth.Sound(str(SAMPLE)).convert_to_mono()
    rate = round(sound.sampling_frequency)
    samples = sound.values[0]
    assert core.hnr_db(samples, rate) == pytest.approx(extract_hnr(sound).mean_hnr_db, abs=0.2)
    contour = core.intensity(samples, rate)
    assert contour["mean_db"] == extract_intensity(sound, min_pitch=75).mean_db
    oracle = sound.to_intensity(minimum_pitch=75)
    assert contour["first_time_s"] == pytest.approx(oracle.x1)
    assert contour["step_s"] == pytest.approx(oracle.dx)
    np.testing.assert_allclose(contour["values_db"], oracle.values[0], atol=1e-5)
    result = core.ltas(samples, rate)
    expected = extract_ltas_measures(sound)
    assert result is not None and expected is not None
    assert result["alpha_ratio_db"] == expected.alpha_ratio_db
    assert result["hammarberg_index_db"] == expected.hammarberg_index_db
    assert result["spectral_slope_db_per_oct"] == expected.spectral_slope_db_per_oct


@pytest.mark.parametrize("rate", [8000, 16000, 22050, 44100, 48000])
def test_clipped_tone_and_added_noise(rate: int) -> None:
    x = np.sin(2 * np.pi * 200 * np.arange(rate) / rate)
    clipped = np.clip(2 * x, -1, 1)
    assert core.hnr_db(clipped, rate) > 50
    noisy = x + np.random.default_rng(0).normal(0, 0.15, len(x))
    reference = extract_hnr(parselmouth.Sound(noisy, rate)).mean_hnr_db
    assert core.hnr_db(noisy, rate) == pytest.approx(reference, abs=0.5)
    contour = core.intensity(clipped, rate, min_pitch=100)
    oracle = parselmouth.Sound(clipped, rate).to_intensity(minimum_pitch=100)
    np.testing.assert_allclose(contour["values_db"], oracle.values[0], atol=0.01)


def test_ltas_hammarberg_interpolates_peak_in_band_49() -> None:
    rate = 44100
    t = np.arange(rate) / rate
    signal = 0.2 * np.sin(2 * np.pi * 500 * t) + 0.4 * np.sin(2 * np.pi * 4950 * t)
    signal += np.random.default_rng(7).normal(0, 0.02, len(t))
    result = core.ltas(signal, rate)
    expected = extract_ltas_measures(parselmouth.Sound(signal, rate))
    assert result is not None and expected is not None
    assert result["hammarberg_index_db"] == pytest.approx(expected.hammarberg_index_db, abs=0.05)
    assert result["alpha_ratio_db"] == pytest.approx(expected.alpha_ratio_db, abs=0.05)
    assert result["spectral_slope_db_per_oct"] == pytest.approx(
        expected.spectral_slope_db_per_oct, abs=0.05
    )


def test_missing_values() -> None:
    for samples in (np.zeros(0), np.zeros(20), np.full(4000, np.nan)):
        assert core.hnr_db(samples, 16000) is None
        assert core.intensity(samples, 16000)["mean_db"] is None
        assert core.ltas(samples, 16000) is None
    assert core.intensity(np.zeros(4000), 16000)["mean_db"] == -300


NODE = """
import { readFileSync } from 'node:fs';
import { deepStrictEqual } from 'node:assert';
import { loadVocalCore } from './web/vocal-core/vocal-core.ts';
const wasm = readFileSync(process.env.VOCAL_CORE_WASM);
const core = await loadVocalCore(await WebAssembly.compile(wasm));
const bytes = readFileSync(0);
const pcm = new Float64Array(bytes.buffer, bytes.byteOffset, bytes.length / 8);
const rate = Number(process.argv[1]);
for (let i = 0; i < 2; i++) {
  const h = core.hnrDb(pcm, rate);
  const v = core.intensity(pcm, rate);
  const l = core.ltas(pcm, rate);
  deepStrictEqual(core.liveAllocations(), {count: 0, bytes: 0});
  const values = [h, v.meanDb, v.firstTimeS, v.stepS, v.valuesDb.length, ...v.valuesDb];
  if (l) values.push(l.alphaRatioDb, l.hammarbergIndexDb, l.spectralSlopeDbPerOct, ...l.bandPower);
  process.stdout.write(Buffer.from(Float64Array.from(values, x => x ?? Infinity).buffer));
}
"""


@pytest.mark.requires_node
def test_native_and_wasm_match_every_bit_and_release_buffers() -> None:
    node = shutil.which("node")
    if node is None or not WASM.is_file():
        if os.environ.get("VOCAL_REQUIRE_RUST_CORE") == "1":
            pytest.fail("Node and the built WASM module are required")
        pytest.skip("Node or the WASM build is missing")
    speech = parselmouth.Sound(str(SAMPLE)).convert_to_mono().values[0]
    for rate, samples in [
        (16000, np.zeros(0)),
        (8000, np.zeros(4000)),
        (16000, np.tile(speech, 2)),
        (44100, speech[:16000]),
        (48000, np.clip(10 * speech[:32000], -1, 1)),
    ]:
        h = core.hnr_db(samples, rate)
        v = core.intensity(samples, rate)
        ltas = core.ltas(samples, rate)
        frames = v["values_db"]
        values = [h, v["mean_db"], v["first_time_s"], v["step_s"], len(frames), *frames]
        if ltas is not None:
            values.extend(
                [
                    ltas["alpha_ratio_db"],
                    ltas["hammarberg_index_db"],
                    ltas["spectral_slope_db_per_oct"],
                    *ltas["band_power"],
                ]
            )
        expected = np.array([np.inf if x is None else x for x in values], dtype="<f8")
        result = subprocess.run(
            [node, "--input-type=module", "-e", NODE, str(rate)],
            input=samples.astype("<f8").tobytes(),
            stdout=subprocess.PIPE,
            env={**os.environ, "VOCAL_CORE_WASM": str(WASM)},
            cwd=REPO,
            check=True,
        )
        assert result.stdout == expected.tobytes() * 2
