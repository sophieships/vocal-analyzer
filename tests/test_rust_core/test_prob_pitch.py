"""Parity and accuracy tests for vocal-core probabilistic pitch (Viterbi + fixed-lag)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import parselmouth
import pytest
import vocal_analyzer_core as vc

REPO = Path(__file__).resolve().parents[2]
SAMPLE_WAV = REPO / "web/app/sample/sample.wav"
WASM_PATH = Path(
    os.environ.get(
        "VOCAL_CORE_WASM",
        REPO / "web/vocal-core/vocal_core_wasm.wasm",
    )
)


def _harmonic_tone(
    f0_hz: float,
    rate: int = 16000,
    duration_s: float = 0.4,
    weights: tuple[float, ...] = (0.4, 0.7, 0.5, 0.3, 0.2),
) -> np.ndarray:
    t = np.arange(int(rate * duration_s), dtype=np.float64) / rate
    x = np.zeros_like(t)
    for k, w in enumerate(weights, start=1):
        x += w * np.sin(2.0 * np.pi * (k * f0_hz) * t)
    return 0.25 * x / max(float(np.max(np.abs(x))), 1e-9)


@pytest.mark.parametrize("f0_hz", [85.0, 170.0, 260.0, 440.0])
def test_viterbi_tracks_low_mid_and_high_harmonic_tones(f0_hz: float) -> None:
    audio = np.concatenate([np.zeros(1600), _harmonic_tone(f0_hz), np.zeros(1600)])
    frames = vc.track_pitch_viterbi(audio, 16000)
    voiced = [f["f0_hz"] for f in frames if f["voiced"] and f["f0_hz"] is not None]
    assert len(voiced) >= 30
    median_f0 = float(np.median(voiced))
    assert abs(median_f0 - f0_hz) / f0_hz < 0.01, f"expected {f0_hz}, got {median_f0}"


def test_viterbi_resists_dominant_second_harmonic_octave_error() -> None:
    audio = _harmonic_tone(170.0, weights=(0.15, 1.0, 0.35, 0.25, 0.20))
    frames = vc.track_pitch_viterbi(audio, 16000)
    voiced = [f["f0_hz"] for f in frames if f["voiced"] and f["f0_hz"] is not None]
    assert len(voiced) >= 30
    assert abs(float(np.median(voiced)) - 170.0) < 3.0


def test_fixed_lag_smoother_matches_offline_viterbi_on_real_speech() -> None:
    sound = parselmouth.Sound(str(SAMPLE_WAV)).convert_to_mono().resample(16000.0)
    samples = np.asarray(sound.values[0], dtype=np.float64)
    offline = vc.track_pitch_viterbi(samples, 16000)
    smoother = vc.FixedLagPitchSmoother(16000, lag_frames=10)
    streamed: list[dict[str, object]] = []
    for start in range(0, len(samples), 320):
        streamed.extend(smoother.push_samples(samples[start : start + 320]))
    streamed.extend(smoother.flush())

    assert len(offline) == len(streamed)
    exact = sum(
        1
        for a, b in zip(offline, streamed, strict=True)
        if a["voiced"] == b["voiced"]
        and (
            (a["f0_hz"] is None and b["f0_hz"] is None)
            or (
                a["f0_hz"] is not None
                and b["f0_hz"] is not None
                and abs(float(a["f0_hz"]) - float(b["f0_hz"])) < 1e-9
            )
        )
    )
    agreement = exact / len(offline)
    assert agreement >= 0.99, f"expected >=99% agreement, got {agreement:.4f}"


@pytest.mark.requires_node
def test_fixed_lag_smoother_is_bit_identical_in_wasm_and_frees_cleanly(tmp_path: Path) -> None:
    node = shutil.which("node")
    if node is None or not WASM_PATH.is_file():
        missing = "node" if node is None else f"{WASM_PATH} (make rust-wasm)"
        if os.environ.get("VOCAL_REQUIRE_RUST_CORE") == "1":
            pytest.fail(f"VOCAL_REQUIRE_RUST_CORE=1, but {missing} is missing.", pytrace=False)
        pytest.skip(f"{missing} is missing")

    sound = parselmouth.Sound(str(SAMPLE_WAV)).convert_to_mono().resample(16000.0)
    samples = np.asarray(sound.values[0][:32000], dtype=np.float64)

    smoother = vc.FixedLagPitchSmoother(16000, lag_frames=10)
    py_frames: list[dict[str, object]] = []
    for start in range(0, len(samples), 320):
        py_frames.extend(smoother.push_samples(samples[start : start + 320]))
    py_frames.extend(smoother.flush())

    pcm_path = tmp_path / "pcm.bin"
    pcm_path.write_bytes(samples.astype("<f8").tobytes())
    script = tmp_path / "run.mjs"
    script.write_text(
        f"""
import {{ readFileSync }} from 'node:fs';
import {{ loadVocalCore }} from '{(REPO / "web/vocal-core/vocal-core.ts").as_posix()}';

const wasmBytes = readFileSync('{WASM_PATH.as_posix()}');
const mod = await WebAssembly.compile(wasmBytes);
const core = await loadVocalCore(mod);
const raw = readFileSync('{pcm_path.as_posix()}');
const pcm = new Float64Array(raw.buffer, raw.byteOffset, raw.byteLength / 8);
const smoother = core.createProbPitchSmoother(16000, 10);
const frames = [];
for (let i = 0; i < pcm.length; i += 320) {{
  frames.push(...JSON.parse(smoother.pushSamples(pcm.subarray(i, i + 320))));
}}
frames.push(...JSON.parse(smoother.flush()));
smoother.free();
const offline = Array.from(core.pitchTrack(pcm, 16000, 75, 600, 0.01, 0.05));
const leaks = core.liveAllocations();
process.stdout.write(JSON.stringify({{ frames, offline, leaks }}));
""",
        encoding="utf-8",
    )
    proc = subprocess.run(
        [node, str(script)],
        check=True,
        capture_output=True,
        text=True,
        cwd=REPO,
    )
    payload = json.loads(proc.stdout)
    assert payload["leaks"] == {"count": 0, "bytes": 0}
    native = vc.track_pitch_viterbi(samples, 16000, pitch_floor_hz=75, pitch_ceiling_hz=600)
    assert payload["offline"] == [x for f in native for x in (f["time_s"], f["f0_hz"] or 0)]
    wasm_frames = payload["frames"]
    assert len(wasm_frames) == len(py_frames)
    for py_f, w_f in zip(py_frames, wasm_frames, strict=True):
        assert w_f["voiced"] == py_f["voiced"]
        assert w_f["time_s"] == py_f["time_s"]
        assert w_f["f0_hz"] == py_f["f0_hz"]
        assert w_f["confidence"] == py_f["confidence"]


def test_rumble_does_not_mask_voice_across_chunks_or_reset() -> None:
    t = np.arange(8000) / 16000
    samples = 0.7 * np.sin(2 * np.pi * 25 * t) + 0.15 * np.sin(2 * np.pi * 200 * t)
    offline = vc.track_pitch_viterbi(samples, 16000)
    assert len(offline) == 46
    assert all(f["f0_hz"] == pytest.approx(200, abs=1) for f in offline)
    smoother = vc.FixedLagPitchSmoother(16000)
    smoother.push_samples(samples[:1721])
    smoother.reset()
    frames = [f for chunk in np.array_split(samples, 37) for f in smoother.push_samples(chunk)]
    assert frames + smoother.flush() == offline


def test_quiet_near_floor_residue_does_not_seed_pitch() -> None:
    t = np.arange(8000) / 16000
    residue = 0.004 * np.sin(2 * np.pi * 65 * t)
    quiet_voice = 0.004 * np.sin(2 * np.pi * 180 * t)
    assert not any(f["voiced"] for f in vc.track_pitch_viterbi(residue, 16000))
    for signal, hz in ((10 * residue, 65), (quiet_voice, 180)):
        frames = vc.track_pitch_viterbi(signal, 16000)
        assert all(f["f0_hz"] == pytest.approx(hz, abs=1) for f in frames)
