"""Node-driven unit tests for practice-logic.ts (the Practice surface math).

Covers the feedback-state thresholds, the session summary (% in target +
medians), the pitch fraction clamp, and the ring geometry — without a DOM or a
microphone. Skips without node.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

PRACTICE_LOGIC_JS = Path("web/app/practice-logic.ts")

HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const [p] = process.argv.slice(2);
global.window = undefined;
const L = require(require('path').resolve(p));

// liveState: the shared classifier with a 1 ST pitch margin. 145 / 2^(1/12)
// = 136.86 Hz and 175 * 2^(1/12) = 185.41 Hz bound the near zone.
const B = {low: 145, high: 175};
assert.strictEqual(L.liveState(160, B, 1), 'in', 'inside band');
assert.strictEqual(L.liveState(145, B, 1), 'in', 'low edge inclusive');
assert.strictEqual(L.liveState(175, B, 1), 'in', 'high edge inclusive');
assert.strictEqual(L.liveState(185, B, 1), 'near', 'within 1 ST over');
assert.strictEqual(L.liveState(186, B, 1), 'out', 'past 1 ST over');
assert.strictEqual(L.liveState(137, B, 1), 'near', 'within 1 ST under');
assert.strictEqual(L.liveState(136, B, 1), 'out', 'past 1 ST under');
assert.strictEqual(L.liveState(140, B), 'out', 'no margin: outside the band is out');
assert.strictEqual(L.liveState(null, B, 1), 'out', 'null is out');
for (const [pitch, expected] of [[56, 'near'], [56.2, 'near'], [55.99, 'out'],
  [59.5, 'near'], [60, 'in'], [60.5, 'in'], [80, 'in'], [80.5, 'near']]) {
  assert.strictEqual(L.liveState(pitch, {low: 60, high: 80}, 1, 2), expected);
}
// 85-155 Hz: 155 * 2^(1/12) = 164.22 Hz, so 164 is near and 200 is out.
assert.strictEqual(L.liveState(164, {low: 85, high: 155}, 1), 'near');
assert.strictEqual(L.liveState(200, {low: 85, high: 155}, 1), 'out');
const range = L.pitchRange({low: 380, high: 420});
assert(L.pitchFraction(400, range.min, range.max) < 1);
assert(L.pitchFraction(700, 0, L.pitchRange({low:650, high:700}).max) < 1);
const tally = {scored:0, within:0};
const hit = {metric:'pitch_hz',observed_value:400,within_target:true,error:2};
L.accumulateExerciseScore(tally, hit, false);
L.accumulateExerciseScore(tally, hit, true);
L.accumulateExerciseScore(tally, {...hit, within_target:false}, true);
L.accumulateExerciseScore(tally, {...hit, observed_value:null}, true);
L.accumulateExerciseScore(tally, {...hit, within_target:undefined}, true);
L.accumulateExerciseScore(tally, {...hit, metric:'formant_dispersion_hz'}, false);
assert.strictEqual(tally.scored,3);
assert.strictEqual(L.onContourPercent(tally.within,tally.scored),67);
// median
assert.strictEqual(L.median([]), null);
assert.strictEqual(L.median([3, 1, 2]), 2, 'odd');
assert.strictEqual(L.median([1, 2, 3, 4]), 2.5, 'even mean of middle');

// summarize: % in target + medians + count
const s = L.summarize([140, 150, 160, 200], [1000, 1100, 1200], 145, 175);
// 150 and 160 are in [145,175] => 2/4 = 50%
assert.strictEqual(s.percentInTarget, 50, '% in target');
assert.strictEqual(s.sampleCount, 4);
assert.strictEqual(s.medianPitch, 155, 'median pitch (mean of 150,160)');
assert.strictEqual(s.medianDispersion, 1100, 'median dispersion');
const empty = L.summarize([], [], 145, 175);
assert.strictEqual(empty.percentInTarget, 0, 'no samples -> 0%');
assert.strictEqual(empty.medianPitch, null);

// pitchFraction clamps and handles empty range
assert.strictEqual(L.pitchFraction(150, 100, 200), 0.5);
assert.strictEqual(L.pitchFraction(50, 100, 200), 0, 'below clamps');
assert.strictEqual(L.pitchFraction(300, 100, 200), 1, 'above clamps');
assert.strictEqual(L.pitchFraction(150, 100, 100), 0, 'empty range -> 0');
assert.strictEqual(L.pitchFraction(null, 100, 200), 0, 'null -> 0');

// createFeedbackDisplay: hold across short unvoiced gaps, paced numeral
const fb = L.createFeedbackDisplay({
  holdMs: 600,
  refreshMs: 150,
  stateFor: (v) => L.liveState(v, {low: 145, high: 175}, 1),
});
let v = fb.update(0, 160);
assert.strictEqual(v.phase, 'live', 'first voiced frame is live');
assert.strictEqual(v.value, 160, 'first voiced frame shows immediately');
assert.strictEqual(v.state, 'in');
assert.strictEqual(v.raw, 160, 'raw echoes the per-frame value');
v = fb.update(20, 200);
assert.strictEqual(v.value, 160, 'numeral does not chase every frame');
assert.strictEqual(v.raw, 200, 'raw still moves per frame');
v = fb.update(40, 210);
assert.strictEqual(v.value, 160, 'still inside the refresh window');
v = fb.update(160, 220);
assert.strictEqual(v.value, 210, 'refresh shows the median of pending frames');
assert.strictEqual(v.state, 'out', 'state follows the smoothed value');
// short unvoiced gap -> hold the last reading
v = fb.update(300, null);
assert.strictEqual(v.phase, 'hold', 'short gap holds');
assert.strictEqual(v.value, 210, 'held value is the last shown one');
assert.strictEqual(v.state, 'out', 'held state frozen');
assert.strictEqual(v.raw, null);
v = fb.update(700, null);
assert.strictEqual(v.phase, 'hold', 'still inside holdMs of last voiced');
// gap longer than holdMs -> idle
v = fb.update(761, null);
assert.strictEqual(v.phase, 'idle', 'long gap goes idle');
assert.strictEqual(v.value, null);
assert.strictEqual(v.state, null);
// voice returns after idle -> immediate live display again
v = fb.update(800, 150);
assert.strictEqual(v.phase, 'live');
assert.strictEqual(v.value, 150, 'fresh voicing shows immediately after idle');
// reset clears the held value
fb.update(900, 160);
fb.reset();
v = fb.update(910, null);
assert.strictEqual(v.phase, 'idle', 'reset drops any held value');
// defaults exist and NaN reads as unvoiced
const fbDefaults = L.createFeedbackDisplay({});
assert.strictEqual(fbDefaults.update(0, NaN).phase, 'idle', 'NaN is unvoiced');

// percentile: linear interpolation, edge cases
assert.strictEqual(L.percentile([], 0.5), null, 'empty -> null');
assert.strictEqual(L.percentile([7], 0.25), 7, 'single sample -> that value');
assert.strictEqual(L.percentile([1, 2, 3, 4, 5], 0.5), 3, 'median by percentile');
assert.strictEqual(L.percentile([1, 2, 3, 4], 0.25), 1.75, 'p25 interpolates');
assert.strictEqual(L.percentile([1, 2, 3, 4], 0.75), 3.25, 'p75 interpolates');

// pitchAmbiguous: only the stable realtime reason excludes a held reading;
// absent or malformed reason arrays stay safe and eligible.
assert.strictEqual(L.pitchAmbiguous({ reasons: ['live_preview', 'pitch_ambiguous'] }), true);
assert.strictEqual(L.pitchAmbiguous({ reasons: ['live_preview'] }), false);
assert.strictEqual(L.pitchAmbiguous({}), false);
assert.strictEqual(L.pitchAmbiguous(null), false);

// sessionCells: [pitch dwell time, pitch in-band %]
const tallies = { inTargetS: 6, pitchScoredS: 10, target: { low: 145, high: 175 } };
let cells = L.sessionCells(tallies);
assert.strictEqual(cells.length, 2);
assert.strictEqual(cells[0].label, 'time in pitch band');
assert.strictEqual(cells[0].timeS, 6, 'pitch cell 0 is dwell time');
assert.strictEqual(cells[1].label, 'pitch in the target band');
assert.strictEqual(cells[1].pct, 60, 'pitch % = inTargetS/pitchScoredS (6/10)');
// empty denominator -> null pct (honest "—"), never a 0/0 NaN
const noData = { inTargetS: 0, pitchScoredS: 0, target: { low: 145, high: 175 } };
assert.strictEqual(L.sessionCells(noData)[1].pct, null, 'no voiced -> null');
// no pitch band targeted (tracking-only profile) -> both cells null, never a
// false 0% / 0:00 against a band that doesn't exist.
const bandless = { inTargetS: 0, pitchScoredS: 10, target: null };
assert.strictEqual(L.sessionCells(bandless)[0].timeS, null, 'no band -> no dwell clock');
assert.strictEqual(L.sessionCells(bandless)[1].pct, null, 'no band -> null %');

// summarize with a null band: medians/count stand, % is null (nothing to score)
const bandlessSummary = L.summarize([150, 160], [1200], null, null);
assert.strictEqual(bandlessSummary.percentInTarget, null, 'no band -> null %');
assert.strictEqual(bandlessSummary.medianPitch, 155);
assert.strictEqual(bandlessSummary.sampleCount, 2);

// createVoicingGate: the first voiced frame after silence never counts (its
// analysis window straddles the onset), a sustained run does, and any unvoiced
// frame re-arms the gate. reset() re-arms it for a fresh take.
const gate = L.createVoicingGate(2);
assert.strictEqual(gate.accept(true), false, 'onset frame is gated');
assert.strictEqual(gate.accept(true), true, 'second consecutive voiced frame counts');
assert.strictEqual(gate.accept(true), true, 'sustained voicing keeps counting');
assert.strictEqual(gate.accept(false), false, 'unvoiced frame never counts');
assert.strictEqual(gate.accept(true), false, 're-onset is gated again');
gate.accept(true);
gate.reset();
assert.strictEqual(gate.accept(true), false, 'reset() re-arms the gate');
const eagerGate = L.createVoicingGate(1);
assert.strictEqual(eagerGate.accept(true), true, 'onsetFrames=1 passes immediately');

// roundStep: coarse display rounding (resonance 10 Hz), null/NaN passthrough
assert.strictEqual(L.roundStep(1243, 10), 1240, 'nearest 10');
assert.strictEqual(L.roundStep(1245, 10), 1250, 'rounds up at the half step');
assert.strictEqual(L.roundStep(193.4, 1), 193, 'step 1 -> integer');
assert.strictEqual(L.roundStep(193.4), 193, 'no step -> integer');
assert.strictEqual(L.roundStep(1243, 0), 1243, 'step 0 treated as 1');
assert.strictEqual(L.roundStep(null, 10), null, 'null passthrough');
assert.ok(isNaN(L.roundStep(NaN, 10)), 'NaN passthrough');

// createRollingEstimate: recency-bounded median + IQR spread, stabilizing gate
const roll = L.createRollingEstimate({ maxAgeMs: 1000, minSamples: 3 });
let r = roll.update(0, 1200);
assert.strictEqual(r.phase, 'stabilizing', 'below minSamples -> stabilizing');
assert.strictEqual(r.value, 1200, 'median of one sample');
assert.strictEqual(r.count, 1);
assert.strictEqual(r.stable, false);
roll.update(100, 1300);
r = roll.update(200, 1100);
assert.strictEqual(r.phase, 'live', 'at minSamples -> live/stable');
assert.strictEqual(r.stable, true);
assert.strictEqual(r.value, 1200, 'robust median across the window');
assert.strictEqual(r.lo, 1150, 'p25 of [1100,1200,1300]');
assert.strictEqual(r.hi, 1250, 'p75 of [1100,1200,1300]');
// null ticks still age out stale samples
r = roll.update(900, null);
assert.strictEqual(r.count, 3, 'within window, null tick keeps samples');
r = roll.update(1150, null);
assert.strictEqual(r.count, 1, 'samples older than maxAgeMs aged out (only t=200 survives)');
assert.strictEqual(r.phase, 'stabilizing', 'window thinned back below minSamples');
r = roll.update(1300, null);
assert.strictEqual(r.phase, 'idle', 'silence past the window -> idle/expired');
assert.strictEqual(r.value, null);
assert.strictEqual(r.count, 0);
// reset clears the window
roll.update(1400, 1000);
roll.reset();
assert.strictEqual(roll.update(1410, null).phase, 'idle', 'reset empties the window');
// defaults exist
assert.strictEqual(L.createRollingEstimate({}).update(0, 500).phase, 'stabilizing', 'defaults ok');
// non-finite / null samples are rejected, not folded into the window (the
// production call site passes raw disp, so this guard is load-bearing)
const guard = L.createRollingEstimate({ maxAgeMs: 1000, minSamples: 1 });
assert.strictEqual(guard.update(0, 1200).count, 1, 'finite sample admitted');
assert.strictEqual(guard.update(10, NaN).count, 1, 'NaN rejected');
assert.strictEqual(guard.update(20, Infinity).count, 1, 'Infinity rejected');
assert.strictEqual(guard.update(30, null).count, 1, 'null rejected');
assert.strictEqual(guard.update(40, 1300).count, 2, 'next finite sample admitted');
// single-sample window: lo === hi === value (a zero-width band arc)
const one = L.createRollingEstimate({ maxAgeMs: 1000, minSamples: 1 }).update(0, 900);
assert.strictEqual(one.lo, 900, 'single sample lo == value');
assert.strictEqual(one.hi, 900, 'single sample hi == value');
// age-out boundary is strict <: a sample exactly maxAgeMs old is kept
const edge = L.createRollingEstimate({ maxAgeMs: 1000, minSamples: 1 });
edge.update(0, 1000);
assert.strictEqual(edge.update(1000, 1100).count, 2, 'sample exactly maxAgeMs old is kept');
assert.strictEqual(edge.update(1001, null).count, 1, 'one ms past maxAgeMs drops it');

// gaugeFields: ring block fields -> gauges, defaulting to pitch
assert.deepStrictEqual(L.gaugeFields(null), ['f0'], 'no layout -> pitch');
assert.deepStrictEqual(L.gaugeFields([]), ['f0'], 'empty layout -> pitch');
assert.deepStrictEqual(
  L.gaugeFields([{ id: 'ring', type: 'ring', fields: ['formant_dispersion'] }]),
  ['formant_dispersion'],
  'resonance only'
);
assert.deepStrictEqual(
  L.gaugeFields([
    { id: 'x', type: 'trace' },
    { id: 'ring', type: 'ring', fields: ['f0', 'formant_dispersion'] },
  ]),
  ['f0', 'formant_dispersion'],
  'both, ring found among other blocks'
);
assert.deepStrictEqual(
  L.gaugeFields([{ id: 'ring', type: 'ring', fields: ['hnr_db'] }]),
  ['f0'],
  'unknown fields dropped -> default'
);
assert.deepStrictEqual(
  L.gaugeFields([{ id: 'ring', type: 'ring' }]),
  ['f0'],
  'ring with no fields -> default'
);

// tracePath: wall-time x axis, gaps at nulls, dots for lone samples
assert.strictEqual(L.tracePath([], 100, 200, 600, 140), '', 'empty -> empty path');
assert.strictEqual(
  L.tracePath([150], 100, 200, 600, 140),
  'M 0.0 70.0 L 0.0 70.0',
  'single sample renders as a dot at x=0'
);
assert.strictEqual(
  L.tracePath([100, 150, 200], 100, 200, 600, 140),
  'M 0.0 140.0 L 300.0 70.0 L 600.0 0.0',
  'continuous run is one segment'
);
assert.strictEqual(
  L.tracePath([150, null, 150], 100, 200, 600, 140),
  'M 0.0 70.0 L 0.0 70.0 M 600.0 70.0 L 600.0 70.0',
  'null breaks the path; x positions keep their packet slots'
);
assert.strictEqual(
  L.tracePath([null, 100, 150, null, NaN], 100, 200, 600, 140),
  'M 150.0 140.0 L 300.0 70.0',
  'leading/trailing gaps consume x slots without drawing'
);

// contourPath: target points mapped to exercise-time x, value y (like the gauge)
assert.strictEqual(L.contourPath([], 8, 100, 200, 560, 64), '', 'no targets -> empty');
const oneTarget = [{ time_s: 0, value: 150 }];
assert.strictEqual(L.contourPath(oneTarget, 0, 100, 200, 560, 64), '', 'zero duration -> empty');
assert.strictEqual(
  L.contourPath([{ time_s: 0, value: 100 }, { time_s: 8, value: 200 }], 8, 100, 200, 560, 64),
  'M 0.0 64.0 L 560.0 0.0',
  'a rising glide maps end-to-end, low value at the bottom'
);
// midpoint target lands halfway across and halfway up
assert.strictEqual(
  L.contourPath([{ time_s: 0, value: 100 }, { time_s: 4, value: 150 }, { time_s: 8, value: 200 }],
    8, 100, 200, 560, 64),
  'M 0.0 64.0 L 280.0 32.0 L 560.0 0.0',
  'midpoint target at half width / half height'
);

// contourObservedPoint: frame timestamp (looped) -> x, observed value -> y
const nullObs = { observed_value: null, timestamp_s: 1 };
assert.strictEqual(L.contourObservedPoint(nullObs, 8, 100, 200, 560, 64), null, 'null observed');
let cp = L.contourObservedPoint({ observed_value: 150, timestamp_s: 4 }, 8, 100, 200, 560, 64);
assert.ok(Math.abs(cp.x - 280) < 1e-6 && Math.abs(cp.y - 32) < 1e-6, 'observed on the contour');
// timestamp beyond the duration loops back
cp = L.contourObservedPoint({ observed_value: 100, timestamp_s: 8 }, 8, 100, 200, 560, 64);
assert.ok(Math.abs(cp.x - 0) < 1e-6, 't == duration loops to x=0');

// contourTracePath: breaks on a backwards x (a loop wrap) and on nulls
assert.strictEqual(L.contourTracePath([]), '', 'empty -> empty');
assert.strictEqual(
  L.contourTracePath([{ x: 0, y: 10 }, { x: 100, y: 20 }, { x: 40, y: 30 }]),
  'M 0.0 10.0 L 100.0 20.0 M 40.0 30.0',
  'a backwards x starts a fresh segment (loop wrap)'
);
assert.strictEqual(
  L.contourTracePath([{ x: 0, y: 10 }, null, { x: 20, y: 30 }]),
  'M 0.0 10.0 M 20.0 30.0',
  'a null breaks the run'
);

// onContourPercent: within/scored -> %, null before anything is scored
assert.strictEqual(L.onContourPercent(0, 0), null, 'nothing scored -> null');
assert.strictEqual(L.onContourPercent(3, 4), 75, '3 of 4 within -> 75%');
assert.strictEqual(L.onContourPercent(0, 5), 0, 'none within -> 0%, not null');

// recentPercentAverage: prefers same-exercise records, falls back to all
assert.strictEqual(L.recentPercentAverage([], 'Glide'), null, 'no records -> null');
assert.strictEqual(L.recentPercentAverage(null, 'Glide'), null, 'null records -> null');
const recs = [
  { exercise: 'Glide', percent_in_target: 60 },
  { exercise: 'Glide', percent_in_target: 80 },
  { exercise: 'Chant', percent_in_target: 20 },
];
assert.strictEqual(L.recentPercentAverage(recs, 'Glide'), 70, 'averages matching exercise (60,80)');
assert.strictEqual(
  L.recentPercentAverage(recs, 'Unseen'),
  (60 + 80 + 20) / 3,
  'no exercise match -> falls back to all records'
);
assert.strictEqual(
  L.recentPercentAverage(recs, null),
  (60 + 80 + 20) / 3,
  'no title -> all records'
);
// non-numeric percent_in_target entries are ignored
const mixed = [
  { exercise: 'x', percent_in_target: 'bad' },
  { exercise: 'x', percent_in_target: 50 },
];
assert.strictEqual(L.recentPercentAverage(mixed, 'x'), 50, 'non-numeric percent dropped');
// "recent" is windowed: only the newest 10 matching records count (records
// arrive newest-first), so months-old takes can't drag the comparison.
const manyRecs = [];
for (let i = 0; i < 10; i++) manyRecs.push({ exercise: 'x', percent_in_target: 80 });
for (let i = 0; i < 30; i++) manyRecs.push({ exercise: 'x', percent_in_target: 20 });
assert.strictEqual(L.recentPercentAverage(manyRecs, 'x'), 80, 'only the newest 10 count');

// percentDelta: direction with a small deadband; null average -> null
assert.strictEqual(L.percentDelta(70, null), null, 'no average -> null');
assert.strictEqual(L.percentDelta(70, 62).direction, 'up', 'above average -> up');
assert.strictEqual(L.percentDelta(70, 62).delta, 8, 'delta is current - average');
assert.strictEqual(L.percentDelta(55, 62).direction, 'down', 'below average -> down');
assert.strictEqual(L.percentDelta(62.5, 62).direction, 'flat', 'within deadband -> flat');
assert.strictEqual(L.percentDelta(null, 62), null, 'null current -> null');

// describeArc / polar are well-formed
const d = L.describeArc(150, 150, 120, 135, 405);
assert.ok(/^M [\d.]+ [\d.]+ A 120 120 0 [01] 0 [\d.]+ [\d.]+$/.test(d), 'arc path shape: ' + d);
const pt = L.polar(150, 150, 120, 90); // 90deg from top = right side
assert.ok(Math.abs(pt.x - 270) < 0.001 && Math.abs(pt.y - 150) < 0.001, 'polar at 90deg');

// levelLabel: -inf / null / NaN read as a quiet humanized state, not jargon
assert.deepStrictEqual(L.levelLabel(-13.94), { text: '-13.9 dBFS', quiet: false });
assert.deepStrictEqual(L.levelLabel(-Infinity), { text: 'waiting for input', quiet: true });
assert.deepStrictEqual(L.levelLabel(null), { text: 'waiting for input', quiet: true });
assert.deepStrictEqual(L.levelLabel(NaN), { text: 'waiting for input', quiet: true });

// levelFraction: -40 dBFS floor, 0 dBFS ceiling, silence -> empty bar
assert.strictEqual(L.levelFraction(-40), 0);
assert.strictEqual(L.levelFraction(-20), 0.5);
assert.strictEqual(L.levelFraction(0), 1);
assert.strictEqual(L.levelFraction(6), 1, 'over-zero clamps');
assert.strictEqual(L.levelFraction(-80), 0, 'very quiet clamps');
assert.strictEqual(L.levelFraction(null), 0);
assert.strictEqual(L.levelFraction(-Infinity), 0);

// voicedPercent: share of wall time; 0/0 must not read as 0% voiced
assert.strictEqual(L.voicedPercent(4, 8), 50);
assert.strictEqual(L.voicedPercent(0, 8), 0);
assert.strictEqual(L.voicedPercent(9, 8), 100, 'clamps over 100');
assert.strictEqual(L.voicedPercent(1, 0), null);
assert.strictEqual(L.voicedPercent(null, 8), null);

// createFrameScheduler: coalesce N schedules in a frame into one flush of the
// latest payload; flush synchronously when there is no requestAnimationFrame.
let raf = [];
let flushed = [];
const sched = L.createFrameScheduler((cb) => { raf.push(cb); }, (p) => flushed.push(p));
sched('a');
sched('b');
sched('c');
assert.strictEqual(raf.length, 1, 'only one frame requested for a burst');
assert.deepStrictEqual(flushed, [], 'nothing painted until the frame runs');
raf[0]();
assert.deepStrictEqual(flushed, ['c'], 'the frame paints only the latest payload');
// The next schedule after the frame ran requests a fresh frame.
sched('d');
assert.strictEqual(raf.length, 2, 'a schedule after the frame ran re-arms');
raf[1]();
assert.deepStrictEqual(flushed, ['c', 'd']);
// No rAF available -> synchronous flush every call (identical, uncoalesced).
let syncFlushed = [];
const syncSched = L.createFrameScheduler(null, (p) => syncFlushed.push(p));
syncSched('x');
syncSched('y');
assert.deepStrictEqual(syncFlushed, ['x', 'y'], 'no rAF -> flush each call synchronously');

// ── ringReadout: the practice ring's spoken (aria-live) readout ─────────────
// A voiced reading: title + numeral + unit + the lower-cased verdict word.
assert.strictEqual(
  L.ringReadout('Live pitch', 180, 'Hz', 'in', null, true),
  'Live pitch 180 Hz, in the target band', 'in-target reads title, value, verdict'
);
assert.strictEqual(
  L.ringReadout('Live pitch', 210, 'Hz', 'near', null, true),
  'Live pitch 210 Hz, near band', 'near verdict'
);
assert.strictEqual(
  L.ringReadout('Live pitch', 120, 'Hz', 'out', null, true),
  'Live pitch 120 Hz, out of band', 'out verdict'
);
// A label (resonance's "Stabilizing…" stage) overrides the verdict word.
assert.strictEqual(
  L.ringReadout('Resonance', 1400, 'Hz', null, 'Stabilizing…', true),
  'Resonance 1400 Hz, Stabilizing…', 'label overrides the verdict'
);
// A value with no verdict and no label (an untargeted metric) falls back to "live".
assert.strictEqual(
  L.ringReadout('Resonance', 1400, 'Hz', null, null, true),
  'Resonance 1400 Hz, live', 'no verdict/label -> live'
);
// Idle (numeral null): a resting word, and it tracks whether a take is running.
assert.strictEqual(
  L.ringReadout('Live pitch', null, 'Hz', null, null, true),
  'Live pitch, listening', 'running + idle -> listening'
);
assert.strictEqual(
  L.ringReadout('Live pitch', null, 'Hz', null, null, false),
  'Live pitch, ready', 'stopped + idle -> ready'
);

// nextReadout: the ≥minGap + changed-text gate behind the ring's spoken live
// region. State advances ONLY when it announces; dedupe wins over the throttle.
const GAP = 600;
// (a) first reading always announces (fresh baseline: empty text, atMs 0; a real
// nowMs is far past the window).
const first = L.nextReadout(
  { text: '', atMs: 0 }, 'Live pitch 180 Hz, in the target band', 1000, GAP
);
assert.deepStrictEqual(
  first,
  { announce: true, text: 'Live pitch 180 Hz, in the target band', atMs: 1000 },
  'first reading announces and advances state'
);
// (b) identical text within the window -> suppressed, baseline unchanged.
assert.deepStrictEqual(
  L.nextReadout(first, 'Live pitch 180 Hz, in the target band', 1300, GAP),
  { announce: false, text: 'Live pitch 180 Hz, in the target band', atMs: 1000 },
  'identical text within the window is suppressed'
);
// (c) identical text PAST the window -> still suppressed (dedupe wins over gap).
assert.deepStrictEqual(
  L.nextReadout(first, 'Live pitch 180 Hz, in the target band', 5000, GAP),
  { announce: false, text: 'Live pitch 180 Hz, in the target band', atMs: 1000 },
  'identical text is deduped even past the window'
);
// (d) changed text within the window -> suppressed by the throttle.
assert.deepStrictEqual(
  L.nextReadout(first, 'Live pitch 185 Hz, near band', 1400, GAP),
  { announce: false, text: 'Live pitch 180 Hz, in the target band', atMs: 1000 },
  'changed text within the window is throttled'
);
// (e) changed text past the window -> announced, timestamp advances to nowMs.
assert.deepStrictEqual(
  L.nextReadout(first, 'Live pitch 185 Hz, near band', 1700, GAP),
  { announce: true, text: 'Live pitch 185 Hz, near band', atMs: 1700 },
  'changed text past the window announces and advances'
);
// (e') a suppressed reading leaves the baseline intact: the next distinct
// reading still measures its gap from the last *spoken* one (atMs 1000), so at
// 1700 (>= 1000 + GAP) it announces even though a throttled call happened at 1400.
assert.strictEqual(
  L.nextReadout(first, 'Live pitch 185 Hz, near band', 1601, GAP).announce,
  true,
  'gap is measured from the last announcement, not the last call'
);
// (f) reset semantics: resetTransport clears prev to { text: '', atMs: 0 }, so
// the next reading announces from scratch instead of deduping against the
// previous take's final reading (same text, but a fresh empty baseline).
const afterReset = L.nextReadout({ text: '', atMs: 0 }, 'Live pitch 185 Hz, near band', 9000, GAP);
assert.deepStrictEqual(
  afterReset,
  { announce: true, text: 'Live pitch 185 Hz, near band', atMs: 9000 },
  'after reset the first reading announces even if it equals last take\'s final text'
);

// takeQuality: a take is poor when under 40% of it had voice or when more
// than 2% of it clipped; clipping is named first.
const q = (durationS, voicedS, clippingFraction) =>
  L.takeQuality({ durationS, voicedS, clippingFraction });
assert.deepStrictEqual(q(30, 25, 0), { kind: 'fine', reason: null },
  'a mostly voiced clean take is fine');
assert.strictEqual(q(100, 40, 0).kind, 'fine', '40% voiced is enough');
assert.strictEqual(q(100, 39, 0).kind, 'little-voice', 'under 40% voiced is too little');
assert.strictEqual(q(40, 10, 0).reason, 'Mostly silence: only 25% of the take had voice.');
assert.strictEqual(q(100, 39.9, 0).reason, 'Mostly silence: only 39% of the take had voice.',
  'the shown share never rounds up to the threshold');
assert.strictEqual(q(10, 0, 0).reason, 'No voice was picked up in this take.');
assert.strictEqual(q(30, 25, 0.02).kind, 'fine', '2% clipping is tolerated');
assert.deepStrictEqual(q(30, 25, 0.06), { kind: 'clipping',
  reason: 'The microphone clipped for 6.0% of the take; move it back or lower the gain.' });
assert.strictEqual(q(40, 10, 0.06).kind, 'clipping', 'clipping is named before too little voice');
assert.strictEqual(q(0, 0, 0).kind, 'fine', 'a zero-length take has no share to judge');

// targetSketchRequest: the "Hear the target" request needs the synthesizer,
// both bands, and no take in progress. The two reasons that hide the block
// (no synthesizer, a missing band) come before a take in progress, so a take
// never reveals a block that is otherwise hidden.
const pitchBand = { low: 165, high: 255 };
const resBand = { low: 1175, high: 1300 };
const sketch = (over) => L.targetSketchRequest({ pitchTarget: pitchBand, resonanceTarget: resBand,
  vowel: 'i', synthesisAvailable: true, takeActive: false, ...over });
assert.deepStrictEqual(sketch({}), { request: { kind: 'target', vowel: 'i' }, reason: null });
assert.deepStrictEqual(sketch({ vowel: 'u' }).request, { kind: 'target', vowel: 'u' });
assert.deepStrictEqual(sketch({ pitchTarget: null }), { request: null, reason: 'missing_band' });
assert.deepStrictEqual(sketch({ resonanceTarget: null }),
  { request: null, reason: 'missing_band' });
assert.deepStrictEqual(sketch({ takeActive: true }), { request: null, reason: 'take_active' });
assert.deepStrictEqual(sketch({ takeActive: true, pitchTarget: null }),
  { request: null, reason: 'missing_band' }, 'a missing band is named before a take in progress');
assert.deepStrictEqual(
  sketch({ synthesisAvailable: false, takeActive: true, resonanceTarget: null }),
  { request: null, reason: 'unavailable' });

console.log('OK');
"""


@pytest.mark.requires_node
def test_practice_logic(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", "--import", "tsx", str(harness), str(PRACTICE_LOGIC_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
