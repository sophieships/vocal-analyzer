"""The browser recorder saves a take in the same WAV format as the native recorder.

The browser capture (web/app/worker/live-capture.ts, writing through
web/app/application/wav.ts) and the native realtime
recorder (realtime/recorder.py) both receive float32 PCM. A saved take must be
the same file on both platforms, so the same audio gives the same analysis.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import parselmouth
import pytest

from tests.helpers.streaming_audio import vowel_like_harmonic
from vocal_analyzer.engine.analyzer import analyze_file, analyze_sound
from vocal_analyzer.realtime.recorder import PcmRecorder
from vocal_analyzer.realtime.transport import decode_pcm_frame

WAV_TS = Path("web/app/application/wav.ts").resolve()
SAMPLE_RATE_HZ = 16_000

HARNESS = r"""
import { readFileSync, writeFileSync } from 'node:fs';
const [modulePath, inputPath, outputPath, chunkSize] = process.argv.slice(2);
const { pcm16, recordingFile } = await import(modulePath);
const input = readFileSync(inputPath);
const samples = new Float32Array(input.buffer, input.byteOffset, input.byteLength / 4);
const chunks = [];
for (let start = 0; start < samples.length; start += Number(chunkSize))
  chunks.push(pcm16(samples.slice(start, start + Number(chunkSize))).buffer);
const file = recordingFile(chunks, samples.length, SAMPLE_RATE, "take.wav");
writeFileSync(outputPath, Buffer.from(await file.arrayBuffer()));
"""


def _browser_wav(tmp_path: Path, samples: np.ndarray, *, chunk_size: int = 1_000) -> bytes:
    harness = tmp_path / "harness.mjs"
    harness.write_text(HARNESS.replace("SAMPLE_RATE", str(SAMPLE_RATE_HZ)), encoding="utf-8")
    source = tmp_path / "samples.f32"
    source.write_bytes(samples.astype("<f4").tobytes())
    output = tmp_path / "browser.wav"
    result = subprocess.run(
        [
            "node",
            "--import",
            "tsx",
            str(harness),
            WAV_TS.as_uri(),
            str(source),
            str(output),
            str(chunk_size),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    return output.read_bytes()


def _native_wav(tmp_path: Path, samples: np.ndarray) -> Path:
    recorder = PcmRecorder(sample_rate_hz=SAMPLE_RATE_HZ, temp_dir=tmp_path / "raw")
    interleaved, _ = decode_pcm_frame(samples.astype("<f4").tobytes(), channel_count=1)
    recorder.append_samples(interleaved)
    return recorder.finalize_wav(tmp_path / "native.wav")


@pytest.mark.requires_node
@pytest.mark.live_python
def test_browser_take_is_byte_identical_to_the_native_take(tmp_path: Path) -> None:
    rng = np.random.default_rng(599)
    edges = np.array(
        [
            0.0,
            1.0,
            -1.0,
            1.5,
            -2.0,
            # Values whose scaled sample lands exactly on .5 check rounding.
            0.5 / 32767,
            1.5 / 32767,
            -0.5 / 32767,
            -2.5 / 32767,
            np.nextafter(np.float32(1.0), np.float32(0.0)),
        ],
        dtype=np.float32,
    )
    noise = rng.uniform(-1.2, 1.2, SAMPLE_RATE_HZ * 2).astype(np.float32)
    samples = np.concatenate([edges, noise])

    native = _native_wav(tmp_path, samples).read_bytes()

    assert _browser_wav(tmp_path, samples) == native


@pytest.mark.requires_node
@pytest.mark.live_python
def test_browser_take_analysis_matches_the_float_input(tmp_path: Path) -> None:
    vowel = vowel_like_harmonic(sample_rate_hz=SAMPLE_RATE_HZ, duration_s=3.0, f0_hz=190.0)
    # Break the ceiling-search tie between perfectly stationary harmonic tracks.
    noise = np.random.default_rng(599).normal(0, 0.002, vowel.samples.size)
    samples = vowel.samples + noise.astype(np.float32)
    int16_path = tmp_path / "take.wav"
    int16_path.write_bytes(_browser_wav(tmp_path, samples))

    exact = analyze_sound(parselmouth.Sound(samples.astype(np.float64), SAMPLE_RATE_HZ))
    quantized = analyze_file(int16_path)

    assert quantized.pitch.median == pytest.approx(exact.pitch.median, abs=0.5)
    exact_formants = exact.formants.primary_aggregate()
    quantized_formants = quantized.formants.primary_aggregate()
    assert exact_formants is not None and quantized_formants is not None
    assert exact_formants.f1_median == pytest.approx(550, rel=0.01)
    assert exact_formants.f2_median == pytest.approx(1700, rel=0.01)
    assert quantized_formants.f1_median == pytest.approx(exact_formants.f1_median, rel=0.01)
    assert quantized_formants.f2_median == pytest.approx(exact_formants.f2_median, rel=0.01)
