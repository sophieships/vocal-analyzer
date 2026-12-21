"""Node-driven unit tests for compare-logic.ts (Studio A/B compare math).

Pins the pure logic the jsdom compare view can't cover with a single fixture:
whether a headline's method changed between the two takes, the headline
values, the overlay preparation and the "<a>/vs/<b>" deep-link grammar.
Skips without node.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

COMPARE_LOGIC_JS = Path("web/app/studio/compare-logic.ts")

HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const [p] = process.argv.slice(2);
global.window = undefined;
const C = require(require("path").resolve(p));
const oldMethod = {
  headlines: {f0: 100, formant_dispersion: 1100},
  method_versions: {f0: "1", formant_dispersion: "1"},
};
const newMethod = {
  headlines: {f0: 120, formant_dispersion: 1200},
  method_versions: {f0: "1", formant_dispersion: "2"},
};
assert.strictEqual(C.methodChanged(oldMethod, newMethod, 'f0'), false);
assert.strictEqual(C.methodChanged(oldMethod, newMethod, 'formant_dispersion'), true);
assert.strictEqual(C.methodChanged(newMethod, newMethod, 'formant_dispersion'), false);

const automatic = {
  ...newMethod,
  analysisSettings: {max_formant_hz: null, optimize_formant_ceiling: false, formant_mode: 'both'},
};
for (const setting of [
  {max_formant_hz: 4800},
  {optimize_formant_ceiling: true},
  {formant_mode: 'whole'},
]) {
  const stored = {...automatic, analysisSettings: {...automatic.analysisSettings, ...setting}};
  assert.strictEqual(C.methodChanged(automatic, stored, 'formant_dispersion'), true);
  assert.strictEqual(C.methodChanged(automatic, stored, 'f0'), false);
}
const fixed = {...automatic, analysisSettings: {max_formant_hz: 4800}};
const otherFixed = {...automatic, analysisSettings: {max_formant_hz: 5000}};
assert.strictEqual(C.methodChanged(fixed, otherFixed, 'formant_dispersion'), true);
const sameFormants = {...automatic, analysisSettings: {
  ...automatic.analysisSettings, alignment_backend: 'mfa', goal_profile: 'feminine_reference',
}};
assert.strictEqual(C.methodChanged(automatic, sameFormants, 'formant_dispersion'), false);
assert.strictEqual(C.methodChanged(fixed, newMethod, 'formant_dispersion'), false);
assert.strictEqual(C.methodChanged(automatic, {
  ...newMethod, analysisSettings: {optimize_formant_ceiling: null},
}, 'formant_dispersion'), false);


// ── parseCompareArg / compareArg: the deep-link grammar ──────────────────────
assert.deepStrictEqual(C.parseCompareArg('sess-a/vs/sess-b'), { aId: 'sess-a', bId: 'sess-b' });
assert.strictEqual(C.parseCompareArg('sess-a'), null, 'plain single-session arg -> null');
assert.strictEqual(C.parseCompareArg(null), null, 'null arg -> null');
assert.strictEqual(C.parseCompareArg('/vs/b'), null, 'empty A -> null');
assert.strictEqual(C.parseCompareArg('a/vs/'), null, 'empty B -> null');
// Ids that themselves contain slashes still round-trip (non-greedy first half).
assert.deepStrictEqual(C.parseCompareArg(C.compareArg('a/b', 'c').slice('recordings/'.length)),
  { aId: 'a/b', bId: 'c' });
assert.strictEqual(C.compareArg('a/b', 'c'), 'recordings/a/b/vs/c');

// ── headlineValue ────────────────────────────────────────────────────────────
assert.strictEqual(C.headlineValue({ headlines: { f0: 126 } }, 'f0'), 126);
assert.strictEqual(C.headlineValue({ headlines: {} }, 'f0'), null, 'missing key -> null');
assert.strictEqual(C.headlineValue({}, 'f0'), null, 'no headlines -> null');
assert.strictEqual(C.headlineValue(null, 'f0'), null, 'no session -> null');

// ── overlay preparation: delegates to the shared timeline math ───────────────
var timeline = { duration: 10, pitch_contour: [[0, 100]], formant_tracks: [] };
var overlay = C.sampleOverlay(C.prepareOverlay({ durationSeconds: 99, timeline: timeline }), 350);
assert.strictEqual(overlay.duration, 10, 'timeline duration wins');
assert.strictEqual(overlay.pitch.step, 0.1, 'grid step = duration / bucketCount');
assert.ok(overlay.pitch.values.includes(100), 'resampling preserves the available pitch');
assert.strictEqual(C.prepareOverlay({ timeline: {} }), null, 'missing duration -> no overlay');
var spaced = C.prepareOverlay({
  timeline: { duration: 1, pitch_contour: [] },
  resonance: [[0, 1000], [0.1, 1750], [0.2, 1000]],
});
assert.deepStrictEqual(
  spaced.dispersion, [[0, 1000], [0.1, 1000], [0.2, 1000]], 'the F1-F3 lane smooths the series'
);

// ── compareResonanceScale: voiced-duration MDC95 floor ───────────────────────
const makeScaleSide = (scale, voiced_s, version = '2') => ({
  audio_info: { sample_rate: 16000, setup_fingerprint: 'a'.repeat(32) },
  headlines: { resonance_scale: scale },
  method_versions: { resonance_scale: version },
  metrics: [{ key: 'resonance_scale', extras: voiced_s == null ? {} : { voiced_s } }],
});
const shortNoise = C.compareResonanceScale(makeScaleSide(1.0, 7.6), makeScaleSide(1.03, 7.6));
assert.strictEqual(shortNoise.steady, true, '3% shift at 7.6 s voiced is below 6.12% MDC95');
assert.ok(Math.abs(shortNoise.mdc95Pct - 6.12) < 1e-6);

const shortReal = C.compareResonanceScale(makeScaleSide(1.0, 7.6), makeScaleSide(1.07, 7.6));
assert.strictEqual(shortReal.steady, false, '7% shift at 7.6 s voiced exceeds 6.12% MDC95');

const longNoise = C.compareResonanceScale(makeScaleSide(1.0, 33.0), makeScaleSide(1.03, 35.0));
assert.strictEqual(longNoise.steady, true, '3% shift at >=32.31 s voiced is below 3.21% MDC95');
assert.ok(Math.abs(longNoise.mdc95Pct - 3.21) < 1e-6);

const longReal = C.compareResonanceScale(makeScaleSide(1.0, 33), makeScaleSide(1.04, 35));
assert.strictEqual(longReal.steady, false, '4% shift exceeds the long recording threshold');

const mixedLen = C.compareResonanceScale(makeScaleSide(1.0, 7.6), makeScaleSide(1.04, 35.0));
assert.strictEqual(mixedLen.steady, true, 'uses shorter voiced duration floor');

const unknownLen = C.compareResonanceScale(makeScaleSide(1.0, null), makeScaleSide(1.04, 35.0));
assert.strictEqual(unknownLen.steady, true, 'missing voiced_s uses conservative 6.12% floor');

const midPoint = C.compareResonanceScale(makeScaleSide(1.0, 15.46), makeScaleSide(1.04, 15.46));
assert.strictEqual(midPoint.steady, true, '4% shift at 15.46 s voiced is below 4.2% MDC95');
assert.ok(Math.abs(midPoint.mdc95Pct - 4.2) < 1e-6);

const a = { sample_rate: 15999, effective_bandwidth_hz: 4000, noise_floor_dbfs: -50,
  estimated_snr_db: 25, setup_fingerprint: 'a'.repeat(32) };
const b = { sample_rate: 16000, effective_bandwidth_hz: 4001, noise_floor_dbfs: -65,
  estimated_snr_db: 40, setup_fingerprint: 'b'.repeat(32) };
for (const [left, right] of [[a,b], [b,a]]) {
  assert.deepStrictEqual(C.captureMismatches(left, right), [
    'setup_fingerprint_mismatch', 'sample_rate_mismatch', 'effective_bandwidth_mismatch',
    'noise_floor_mismatch', 'snr_mismatch',
  ]);
}
assert.deepStrictEqual(C.captureMismatches(b, {sample_rate: 31999, noise_floor_dbfs: -51,
  estimated_snr_db: 26, effective_bandwidth_hz: 8000}), []);
assert.deepStrictEqual(C.captureMismatches(undefined, b), []);
for (const missing of [undefined, { sample_rate: 16000 }, { ...b, setup_fingerprint: null }]) {
  const known = makeScaleSide(1, 30);
  const other = { ...makeScaleSide(1.05, 30), audio_info: missing };
  for (const [left, right] of [[known, other], [other, known], [other, other]]) {
    const withheld = C.compareResonanceScale(left, right);
    assert.strictEqual(withheld.deltaPct, null);
    assert.strictEqual(withheld.steady, false);
  }
}

console.log('OK');
"""


@pytest.mark.requires_node
def test_compare_logic(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", "--import", "tsx", str(harness), str(COMPARE_LOGIC_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
