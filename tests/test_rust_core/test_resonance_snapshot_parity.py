"""Parity and WebAssembly bit-identity tests for vocal-core's personal vowel snapshot."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
import vocal_analyzer_core

from tests.test_rust_core.replay import REPO
from tests.test_rust_core.wasm import WASM, wasm_node

pytestmark = pytest.mark.xdist_group("rust-core-wasm")


def _synth_vowel(
    f0_start: float,
    f0_end: float,
    scale: float,
    duration_s: float,
    sr: int = 48_000,
) -> np.ndarray:
    n = round(sr * duration_s)
    formants = [
        (700.0 * scale, 90.0 * scale),
        (1200.0 * scale, 120.0 * scale),
        (2600.0 * scale, 160.0 * scale),
        (3600.0 * scale, 200.0 * scale),
    ]
    t_frac = np.arange(n, dtype=np.float64) / n
    f0 = f0_start + (f0_end - f0_start) * t_frac
    phase = np.cumsum(2.0 * np.pi * f0 / sr)
    out = np.zeros(n, dtype=np.float64)
    for k in range(1, 32):
        fk = k * f0
        active = fk <= 5000.0
        if not np.any(active):
            break
        # Realistic glottal 1/f^1.5 rolloff times all-pole vocal tract transfer function H(f).
        h = np.where(active, (200.0 / np.maximum(fk, 1.0)) ** 1.5, 0.0)
        for fc, bw in formants:
            r = fk / fc
            denom = np.sqrt((1.0 - r * r) ** 2 + (fk * bw / (fc * fc)) ** 2)
            h = h / np.maximum(denom, 1e-4)
        out += h * np.sin(k * phase)
    peak = float(np.max(np.abs(out))) or 1.0
    return (out / peak * 0.3).astype(np.float32)


def test_snapshot_session_tracks_brightness_shift_across_pitch() -> None:
    sr = 48_000
    hop = round(sr * 0.020)
    session = vocal_analyzer_core.ResonanceSnapshotSession(sr)
    assert not session.has_snapshot

    cal = _synth_vowel(130.0, 175.0, 1.0, 1.2, sr)
    session.start_calibration()
    for i in range(0, len(cal), hop):
        update = json.loads(session.accept_samples(cal[i : i + hop]))
        assert update["mode"] == "calibrating"
    summary = json.loads(session.finish_calibration())
    assert session.has_snapshot
    assert summary["frame_count"] >= 20
    assert summary["glide_semitones"] >= 3.0
    assert summary["coverage_below_2500_hz"] >= 0.7

    for target_scale, expected_pct in [(1.0, 0.0), (1.10, 10.0), (0.90, -10.0)]:
        query = _synth_vowel(240.0, 240.0, target_scale, 0.30, sr)
        shifts: list[float] = []
        for i in range(0, len(query), hop):
            upd = json.loads(session.accept_samples(query[i : i + hop]))
            assert upd["mode"] == "tracking"
            if upd["match"] and upd["match"]["shift_pct"] is not None:
                shifts.append(float(upd["match"]["shift_pct"]))
        assert shifts, f"expected valid matches for scale={target_scale}"
        med = float(np.median(shifts))
        assert abs(med - expected_pct) < 2.5, f"scale={target_scale}: got {med}%"

    session.clear_snapshot()
    assert not session.has_snapshot


def test_snapshot_rejects_low_sample_rate() -> None:
    with pytest.raises(ValueError, match="16000"):
        vocal_analyzer_core.ResonanceSnapshotSession(8_000)


@pytest.mark.parametrize("sr", [16_000, 48_000])
def test_snapshot_session_is_bit_identical_in_wasm_and_frees_cleanly(
    tmp_path: Path, sr: int
) -> None:
    node = wasm_node()
    hop = round(sr * 0.020)
    cal = _synth_vowel(130.0, 175.0, 1.0, 1.2, sr)
    query = _synth_vowel(240.0, 240.0, 1.10, 0.24, sr)

    native = vocal_analyzer_core.ResonanceSnapshotSession(sr)

    def feed(audio: np.ndarray) -> list[str]:
        return [native.accept_samples(audio[i : i + hop]) for i in range(0, len(audio), hop)]

    native.start_calibration()
    native_cal = feed(cal)
    native_summary = native.finish_calibration()
    native_track = feed(query)
    assert [json.loads(frame)["match"] for frame in native_track[:2]] == [None, None]
    assert json.loads(native_track[2])["match"]["shift_pct"] is not None
    # End partway through both a hop and a decimation step before restarting the same vowel.
    native.accept_samples(query[:101])
    native.reset_input()
    assert feed(query) == native_track

    native.start_calibration()
    native.accept_samples(cal)
    native.start_calibration()
    assert native.has_snapshot
    native.accept_samples(query[:hop])
    with pytest.raises(ValueError, match=r"^insufficient_voiced_frames$"):
        native.finish_calibration()
    assert feed(query) == native_track
    native.start_calibration()
    native.clear_snapshot()
    assert not native.has_snapshot
    with pytest.raises(ValueError, match=r"^not_calibrating$"):
        native.finish_calibration()
    assert json.loads(native.accept_samples(query))["mode"] == "idle"

    cal_path = tmp_path / "cal.f32"
    query_path = tmp_path / "query.f32"
    cal.astype("<f4").tofile(cal_path)
    query.astype("<f4").tofile(query_path)

    script = f"""
import assert from 'node:assert/strict';
import {{ readFileSync }} from 'node:fs';
import {{ loadVocalCore }} from './web/vocal-core/vocal-core.ts';
const mod = await WebAssembly.compile(readFileSync({json.dumps(str(WASM))}));
const core = await loadVocalCore(mod);
const before = core.liveAllocations();
const calBuf = readFileSync({json.dumps(str(cal_path))});
const qBuf = readFileSync({json.dumps(str(query_path))});
const cal = new Float32Array(calBuf.buffer, calBuf.byteOffset, calBuf.byteLength / 4);
const query = new Float32Array(qBuf.buffer, qBuf.byteOffset, qBuf.byteLength / 4);
const hop = {hop};
const sess = core.createSnapshotSession({sr});
sess.startCalibration();
const calOut = [];
for (let i = 0; i < cal.length; i += hop) {{
  calOut.push(sess.acceptSamples(cal.subarray(i, Math.min(i + hop, cal.length))));
}}
const summary = sess.finishCalibration();
const track = () => Array.from({{ length: query.length / hop }}, (_, i) =>
  sess.acceptSamples(query.subarray(i * hop, (i + 1) * hop))
);
const trackOut = track();
sess.acceptSamples(query.subarray(0, 101));
sess.resetInput();
assert.deepEqual(track(), trackOut);
sess.startCalibration();
sess.acceptSamples(cal);
sess.startCalibration();
sess.acceptSamples(query.subarray(0, hop));
assert.throws(() => sess.finishCalibration(), {{ message: 'insufficient_voiced_frames' }});
assert.deepEqual(track(), trackOut);
sess.startCalibration();
sess.clear();
assert.throws(() => sess.finishCalibration(), {{ message: 'not_calibrating' }});
assert.equal(JSON.parse(sess.acceptSamples(query)).mode, 'idle');
sess.free();
const after = core.liveAllocations();
console.log(JSON.stringify({{ before, after, summary, calOut, trackOut }}));
"""
    proc = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    wasm_data = json.loads(proc.stdout)
    assert wasm_data["before"] == {"count": 0, "bytes": 0}
    assert wasm_data["after"] == {"count": 0, "bytes": 0}
    assert wasm_data["summary"] == native_summary
    assert wasm_data["calOut"] == native_cal
    assert wasm_data["trackOut"] == native_track


def test_snapshot_calibrates_from_single_large_chunk_with_silent_tail() -> None:
    sr = 16_000
    cal = _synth_vowel(130.0, 175.0, 1.0, 1.0, sr)
    buf = np.concatenate([cal, np.zeros(int(0.35 * sr), dtype=np.float32)])
    session = vocal_analyzer_core.ResonanceSnapshotSession(sr)
    session.start_calibration()
    session.accept_samples(buf)
    summary = json.loads(session.finish_calibration())
    assert summary["frame_count"] >= 40
