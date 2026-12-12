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
from parselmouth import praat

REPO = Path(__file__).resolve().parents[2]
SAMPLE = REPO / "web/app/sample/sample.wav"
WASM = Path(os.environ.get("VOCAL_CORE_WASM", REPO / "web/vocal-core/vocal_core_wasm.wasm"))


def _praat_hnr(sound):
    values = sound.to_harmonicity_cc(minimum_pitch=75).values[0]
    return round(float(values[values != -200].mean()), 1)


def _praat_ltas(sound):
    spectrum = praat.call(sound, "To Ltas", 100)
    low = praat.call(spectrum, "Get mean", 50, 1000, "energy")
    high = praat.call(spectrum, "Get mean", 1000, 5000, "energy")
    peak_low = praat.call(spectrum, "Get maximum", 0, 2000, "Parabolic")
    peak_high = praat.call(spectrum, "Get maximum", 2000, 5000, "Parabolic")
    levels = praat.call(spectrum, "To Matrix").values[0, 1:50]
    slope = np.polyfit(np.log2(np.arange(150, 5000, 100)), levels, 1)[0]
    return round(high - low, 2), round(peak_low - peak_high, 2), round(slope, 2)


def test_sample_matches_saved_measures_and_intensity_grid() -> None:
    sound = parselmouth.Sound(str(SAMPLE)).convert_to_mono()
    rate = round(sound.sampling_frequency)
    samples = sound.values[0]
    assert core.hnr_db(samples, rate) == pytest.approx(_praat_hnr(sound), abs=0.2)
    contour = core.intensity(samples, rate)
    oracle = sound.to_intensity(minimum_pitch=75)
    assert contour["mean_db"] == round(float(oracle.values.mean()), 2)
    assert contour["first_time_s"] == pytest.approx(oracle.x1)
    assert contour["step_s"] == pytest.approx(oracle.dx)
    np.testing.assert_allclose(contour["values_db"], oracle.values[0], atol=1e-5)
    result = core.ltas(samples, rate)
    expected = _praat_ltas(sound)
    assert result is not None and expected is not None
    assert result["alpha_ratio_db"] == expected[0]
    assert result["hammarberg_index_db"] == expected[1]
    assert result["spectral_slope_db_per_oct"] == expected[2]


@pytest.mark.parametrize("rate", [8000, 16000, 22050, 44100, 48000])
def test_clipped_tone_and_added_noise(rate: int) -> None:
    x = np.sin(2 * np.pi * 200 * np.arange(rate) / rate)
    clipped = np.clip(2 * x, -1, 1)
    assert core.hnr_db(clipped, rate) > 50
    noisy = x + np.random.default_rng(0).normal(0, 0.15, len(x))
    reference = _praat_hnr(parselmouth.Sound(noisy, rate))
    assert core.hnr_db(noisy, rate) == pytest.approx(reference, abs=0.5)
    contour = core.intensity(clipped, rate, min_pitch=100)
    oracle = parselmouth.Sound(clipped, rate).to_intensity(minimum_pitch=100)
    np.testing.assert_allclose(contour["values_db"], oracle.values[0], atol=0.01)


def test_ltas_hammarberg_interpolates_peak_in_band_49() -> None:
    rate = 44100
    t = np.arange(rate) / rate
    signal = 0.2 * np.sin(2 * np.pi * 500 * t) + 0.4 * np.sin(2 * np.pi * 4985 * t)
    signal += np.random.default_rng(7).normal(0, 0.02, len(t))
    result = core.ltas(signal, rate)
    expected = _praat_ltas(parselmouth.Sound(signal, rate))
    assert result is not None and expected is not None
    assert result["hammarberg_index_db"] == pytest.approx(expected[1], abs=0.05)
    assert result["alpha_ratio_db"] == pytest.approx(expected[0], abs=0.05)
    assert result["spectral_slope_db_per_oct"] == pytest.approx(expected[2], abs=0.05)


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
