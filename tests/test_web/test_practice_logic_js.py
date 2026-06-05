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

// describeArc / polar are well-formed
const d = L.describeArc(150, 150, 120, 135, 405);
assert.ok(/^M [\d.]+ [\d.]+ A 120 120 0 [01] 0 [\d.]+ [\d.]+$/.test(d), 'arc path shape: ' + d);
const pt = L.polar(150, 150, 120, 90); // 90deg from top = right side
assert.ok(Math.abs(pt.x - 270) < 0.001 && Math.abs(pt.y - 150) < 0.001, 'polar at 90deg');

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
