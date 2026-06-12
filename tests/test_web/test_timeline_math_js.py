"""Node-driven unit tests for timeline-math.js (pure contour smoothing).

Pins the behavior that makes the Studio timeline legible: time-windowed
moving-median smoothing (a spike flattens, nulls never gain voicing) and
short-gap bridging (phrases join into one stroke, real pauses stay broken).
Skips without node.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

TIMELINE_MATH_JS = Path("src/vocal_analyzer/web/static/timeline-math.js")

HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const [p] = process.argv.slice(2);
global.window = undefined;
vm.runInThisContext(fs.readFileSync(p, 'utf8'), { filename: p });
const M = globalThis.vaTimelineMath;

// movingMedian: a single-frame spike is replaced by the window median.
const spiky = [[0.00, 100], [0.01, 100], [0.02, 400], [0.03, 100], [0.04, 100]];
const smooth = M.movingMedian(spiky, 0.05);
assert.strictEqual(smooth[2][1], 100, 'spike flattened to the window median');
assert.strictEqual(smooth[2][0], 0.02, 'time grid preserved');
assert.strictEqual(smooth.length, spiky.length, 'one output per input');

// movingMedian: the window is a TIME window — points outside t±w/2 are ignored.
const far = [[0.0, 100], [10.0, 900], [20.0, 100]];
assert.deepStrictEqual(
  M.movingMedian(far, 0.5), far,
  'distant points never smooth each other'
);

// movingMedian: null (unvoiced) points stay null — smoothing must not invent
// voicing — and null neighbors are skipped when computing the median.
const gappy = [[0.00, 100], [0.01, null], [0.02, 104], [0.03, null], [0.04, 100]];
const gs = M.movingMedian(gappy, 0.05);
assert.strictEqual(gs[1][1], null, 'null stays null');
assert.strictEqual(gs[3][1], null, 'null stays null');
assert.strictEqual(gs[2][1], 100, 'median skips null neighbors');

// movingMedian: empty / null input -> empty output.
assert.deepStrictEqual(M.movingMedian([], 0.2), []);
assert.deepStrictEqual(M.movingMedian(null, 0.2), []);

// bridgeGaps: a short unvoiced gap is filled by linear interpolation.
const shortGap = [[0.0, 100], [0.1, null], [0.2, 200]];
const bridged = M.bridgeGaps(shortGap, 0.25);
assert.ok(Math.abs(bridged[1][1] - 150) < 1e-9, 'midpoint interpolates to 150');
assert.strictEqual(shortGap[1][1], null, 'input is not mutated');

// bridgeGaps: gaps longer than the bridge window stay null (real pauses).
const longGap = [[0.0, 100], [0.5, null], [1.0, 200]];
assert.strictEqual(M.bridgeGaps(longGap, 0.25)[1][1], null, 'long gap stays broken');

// bridgeGaps: leading/trailing null runs have one anchor only — untouched.
const edges = [[0.0, null], [0.1, 100], [0.2, null]];
const be = M.bridgeGaps(edges, 1.0);
assert.strictEqual(be[0][1], null, 'leading null untouched');
assert.strictEqual(be[2][1], null, 'trailing null untouched');

// bridgeGaps: multi-point gaps interpolate every frame in the run.
const run = [[0.0, 100], [0.05, null], [0.1, null], [0.15, null], [0.2, 300]];
const br = M.bridgeGaps(run, 0.25);
assert.ok(Math.abs(br[1][1] - 150) < 1e-9);
assert.ok(Math.abs(br[2][1] - 200) < 1e-9);
assert.ok(Math.abs(br[3][1] - 250) < 1e-9);

console.log('OK');
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend JS tests")
def test_timeline_math(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", str(harness), str(TIMELINE_MATH_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
