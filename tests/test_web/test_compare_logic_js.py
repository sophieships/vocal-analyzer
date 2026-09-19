"""Node-driven unit tests for compare-logic.js (Studio A/B compare math).

Pins the pure logic the jsdom compare view can't cover with a single fixture:
the pair-suggestion heuristic (nearest earlier take by duration), the
band-relative headline delta rows, and the "<a>/vs/<b>" deep-link grammar.
Skips without node.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

COMPARE_LOGIC_JS = Path("src/vocal_analyzer/web/static/compare-logic.js")

HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const [p] = process.argv.slice(2);
global.window = undefined;
vm.runInThisContext(fs.readFileSync(p, 'utf8'), { filename: p });
const C = globalThis.vaCompareLogic;
const oldMethod = {headlines: {f0: 100}, analysis_method_version: "1"};
const newMethod = {headlines: {f0: 120}, analysis_method_version: {median: "2"}};
assert.strictEqual(C.headlineDeltas(oldMethod, newMethod)[0].methodMismatch, true);
assert.strictEqual(C.headlineDeltas(oldMethod, newMethod)[0].delta, null);
assert.strictEqual(C.headlineDeltas(newMethod, newMethod)[0].methodMismatch, false);
assert.deepStrictEqual(C.methodMismatches(oldMethod, newMethod), ["median"]);
assert.deepStrictEqual(C.methodMismatches({}, {analysis_method_version: {}}), []);
assert.strictEqual(C.methodVersion(newMethod, "f0"), "2");
assert.strictEqual(C.methodVersion(newMethod, "formant_dispersion"), "1");


// ── parseCompareArg / compareArg: the deep-link grammar ──────────────────────
assert.deepStrictEqual(C.parseCompareArg('sess-a/vs/sess-b'), { aId: 'sess-a', bId: 'sess-b' });
assert.strictEqual(C.parseCompareArg('sess-a'), null, 'plain single-session arg -> null');
assert.strictEqual(C.parseCompareArg(null), null, 'null arg -> null');
assert.strictEqual(C.parseCompareArg('/vs/b'), null, 'empty A -> null');
assert.strictEqual(C.parseCompareArg('a/vs/'), null, 'empty B -> null');
// Ids that themselves contain slashes still round-trip (non-greedy first half).
assert.deepStrictEqual(C.parseCompareArg(C.compareArg('a/b', 'c').slice('analyze/'.length)),
  { aId: 'a/b', bId: 'c' });
assert.strictEqual(C.compareArg('a/b', 'c'), 'analyze/a/b/vs/c');

// ── headlineValue ────────────────────────────────────────────────────────────
assert.strictEqual(C.headlineValue({ headlines: { f0: 126 } }, 'f0'), 126);
assert.strictEqual(C.headlineValue({ headlines: {} }, 'f0'), null, 'missing key -> null');
assert.strictEqual(C.headlineValue({}, 'f0'), null, 'no headlines -> null');
assert.strictEqual(C.headlineValue(null, 'f0'), null, 'no session -> null');

// ── deltaDirection: band-relative goal semantics ─────────────────────────────
var pitchBand = { low: 165, high: 255 };
assert.strictEqual(C.deltaDirection(140, 160, pitchBand), 'toward', 'climb toward band');
assert.strictEqual(C.deltaDirection(160, 140, pitchBand), 'away', 'drop away from band');
assert.strictEqual(C.deltaDirection(300, 260, pitchBand), 'toward', 'easing down from above');
assert.strictEqual(C.deltaDirection(200, 210, pitchBand), 'flat', 'move inside band = flat');
assert.strictEqual(C.deltaDirection(140, 140, pitchBand), 'flat', 'no change = flat');
assert.strictEqual(C.deltaDirection(140, 160, null), 'flat', 'no band = flat');

// ── headlineDeltas: rows, deltas, direction; single-sided + absent handling ──
var targets = {
  pitch: { low: 165, high: 255 },
  resonance: { low: 1175, high: 1600 },
  expressiveness: { low: 3, high: 6 },
};
var A = { headlines: { f0: 140, formant_dispersion: 1100, pitch_expressiveness: 2.5 } };
var B = { headlines: { f0: 160, formant_dispersion: 1090, pitch_expressiveness: 3.5 } };
var rows = C.headlineDeltas(A, B, targets);
assert.strictEqual(rows.length, 3, 'three headline rows');
assert.deepStrictEqual(rows.map(function (r) { return r.key; }),
  ['f0', 'formant_dispersion', 'pitch_expressiveness']);
var f0Row = rows[0];
assert.strictEqual(f0Row.a, 140);
assert.strictEqual(f0Row.b, 160);
assert.strictEqual(f0Row.delta, 20);
assert.strictEqual(f0Row.direction, 'toward', 'pitch climbed toward band');
assert.strictEqual(f0Row.unit, 'Hz');
assert.strictEqual(rows[1].direction, 'away', 'dispersion eased farther below band');
assert.strictEqual(rows[2].direction, 'toward', 'expressiveness rose into band');

// A metric present in only one take: null delta + flat, still rendered.
var oneSided = C.headlineDeltas(
  { headlines: { f0: 140 } },
  { headlines: { formant_dispersion: 1100 } },
  targets,
);
assert.strictEqual(oneSided.length, 2, 'union of present metrics');
assert.ok(oneSided.every(function (r) { return r.delta === null && r.direction === 'flat'; }),
  'single-sided rows carry a null delta');
// A metric absent from both is dropped entirely.
var bothF0 = C.headlineDeltas({ headlines: { f0: 140 } }, { headlines: { f0: 160 } }, targets);
assert.deepStrictEqual(
  bothF0.map(function (r) { return r.key; }),
  ['f0'],
  'metrics absent from both sessions are omitted',
);
// No targets at all: rows still render, direction just stays flat.
assert.ok(C.headlineDeltas(A, B, null).every(function (r) { return r.direction === 'flat'; }),
  'no targets -> flat directions but rows survive');

// ── overlay preparation: delegates to the shared timeline math ───────────────
var calls = [];
globalThis.vaTimelineMath = {
  smoothContours: function () {
    calls.push('smooth');
    return { pitch: [[0, 100]], dispersion: [[0, 1000]] };
  },
  resampleToGrid: function (series, step) {
    calls.push('sample');
    return { step: step, values: [] };
  },
  bucketCount: function () { return 100; },
};
var timeline = { duration: 10, pitch_contour: [[0, 100]], formant_tracks: [] };
var overlay = C.sampleOverlay(C.prepareOverlay({ durationSeconds: 99, timeline: timeline }), 350);
assert.strictEqual(overlay.duration, 10, 'timeline duration wins');
assert.strictEqual(overlay.pitch.step, 0.1, 'grid step = duration / bucketCount');
assert.deepStrictEqual(calls, ['smooth', 'sample', 'sample'],
  'one smoothing pass feeds both cheap per-width resamples');
assert.strictEqual(C.prepareOverlay({ timeline: {} }), null, 'missing duration -> no overlay');
delete globalThis.vaTimelineMath;

// ── suggestPair: nearest earlier take by duration ────────────────────────────
var sessions = [
  { id: 'newest', timestamp: '2026-07-04T10:00:00Z', duration_seconds: 30 },
  { id: 'mid-longdur', timestamp: '2026-07-02T10:00:00Z', duration_seconds: 120 },
  { id: 'mid-neardur', timestamp: '2026-07-01T10:00:00Z', duration_seconds: 31 },
  { id: 'oldest', timestamp: '2026-06-01T10:00:00Z', duration_seconds: 200 },
];
// B defaults to newest; A = the earlier take closest in duration to B (30s).
assert.deepStrictEqual(C.suggestPair(sessions, null), { aId: 'mid-neardur', bId: 'newest' });
// B pinned to the open session: A must still be strictly earlier than B.
assert.deepStrictEqual(C.suggestPair(sessions, 'mid-longdur'),
  { aId: 'oldest', bId: 'mid-longdur' }, 'earlier take, closest duration to 120s');
// Fewer than two sessions -> null.
assert.strictEqual(C.suggestPair([sessions[0]], null), null);
assert.strictEqual(C.suggestPair([], null), null);
// Open session is the oldest -> nothing earlier to pair -> null.
assert.strictEqual(C.suggestPair(sessions, 'oldest'), null, 'no earlier take -> null');

console.log('OK');
"""


@pytest.mark.requires_node
def test_compare_logic(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", str(harness), str(COMPARE_LOGIC_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
