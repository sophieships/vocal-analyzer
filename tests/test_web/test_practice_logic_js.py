"""Node-driven unit tests for practice-logic.js (the Practice surface math).

Covers the feedback-state thresholds, the session summary (% in target +
medians), the pitch fraction clamp, and the ring geometry — without a DOM or a
microphone. Skips without node.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

PRACTICE_LOGIC_JS = Path("src/vocal_analyzer/web/static/practice-logic.js")

HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const [p] = process.argv.slice(2);
global.window = undefined;
vm.runInThisContext(fs.readFileSync(p, 'utf8'), { filename: p });
const L = globalThis.vaPracticeLogic;

// pitchState: in / near (above) / near (just below) / out / null
assert.strictEqual(L.pitchState(160, 145, 175), 'in', 'inside band');
assert.strictEqual(L.pitchState(145, 145, 175), 'in', 'low edge inclusive');
assert.strictEqual(L.pitchState(175, 145, 175), 'in', 'high edge inclusive');
assert.strictEqual(L.pitchState(185, 145, 175), 'near', 'above band is near');
assert.strictEqual(L.pitchState(140, 145, 175), 'near', 'just below (within margin)');
assert.strictEqual(L.pitchState(133, 145, 175), 'near', 'exactly NEAR_MARGIN below is near');
assert.strictEqual(L.pitchState(132, 145, 175), 'out', 'one past NEAR_MARGIN below is out');
assert.strictEqual(L.pitchState(120, 145, 175), 'out', 'far below is out');
assert.strictEqual(L.pitchState(null, 145, 175), 'out', 'null is out');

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
  stateFor: (v) => L.pitchState(v, 145, 175),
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
assert.strictEqual(v.state, 'near', 'state follows the smoothed value');
// short unvoiced gap -> hold the last reading
v = fb.update(300, null);
assert.strictEqual(v.phase, 'hold', 'short gap holds');
assert.strictEqual(v.value, 210, 'held value is the last shown one');
assert.strictEqual(v.state, 'near', 'held state frozen');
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

// dispersionState: symmetric near margins (no overshoot-is-progress direction)
assert.strictEqual(L.dispersionState(1200, 1150, 1300), 'in', 'inside band');
assert.strictEqual(L.dispersionState(1100, 1150, 1300), 'near', 'within margin below');
assert.strictEqual(L.dispersionState(1350, 1150, 1300), 'near', 'within margin above (symmetric)');
assert.strictEqual(L.dispersionState(1361, 1150, 1300), 'out', 'past margin above is out');
assert.strictEqual(L.dispersionState(1080, 1150, 1300), 'out', 'past margin below is out');
assert.strictEqual(L.dispersionState(null, 1150, 1300), 'out', 'null is out');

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

console.log('OK');
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend JS tests")
def test_practice_logic(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", str(harness), str(PRACTICE_LOGIC_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
