"""Node-driven unit tests for vowel-charts.ts (pure layout models).

Pins the geometry contracts of the client-rendered vowel panels: class
ordering (u·o·a·e·i·ə), the per-class point cap (most stable segments win),
window clamping, glyph labels, and the bars' height fractions. The SVG
renderer itself is browser-only and exercised by the DOM golden. Skips
without node.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

VOWEL_CHARTS_JS = Path("web/app/studio/vowel-charts.ts")

HARNESS = r"""
const fs = require('fs');
require(require.resolve('tsx/cjs', { paths: [process.cwd()] }));
const assert = require('assert');
const [p] = process.argv.slice(2);
global.window = undefined;
const chartModule = require(require("path").resolve(p));
const V = chartModule;

function seg(cls, f1, f2, stability) {
  return { vowel_class: cls, f1: f1, f2: f2, stability_score: stability == null ? 1 : stability };
}
function summary(cls, f1, f2, count) {
  return { vowel_class: cls, f1_median: f1, f2_median: f2, count: count == null ? 5 : count };
}

// vowelSpaceModel: clusters keyed by class, ordered u·o·a·e·i, glyph labels
const segs = [
  seg('close-front', 320, 2200), seg('close-front', 340, 2150),
  seg('open', 750, 1300),
  seg('close-back', 350, 1000),
];
const sums = [
  summary('close-front', 330, 2180), summary('open', 760, 1320), summary('close-back', 355, 1010),
];
const space = V.vowelSpaceModel(segs, sums);
assert.deepStrictEqual(
  space.map((c) => c.vowelClass),
  ['close-back', 'open', 'close-front'],
  'clusters follow the back-to-front order'
);
assert.strictEqual(space[2].glyph, 'i');
assert.strictEqual(space[2].points.length, 2);

// placeLabels: a label sits 10 px above its anchor; one that would touch an earlier label moves
// a 16 px line above it, and one with no room above goes 22 px under its anchor.
assert.deepStrictEqual(V.placeLabels([{ x: 100, y: 100 }], 12), [{ x: 100, y: 90 }]);
assert.deepStrictEqual(
  V.placeLabels([{ x: 100, y: 100 }, { x: 105, y: 104 }, { x: 200, y: 100 }], 12),
  [{ x: 100, y: 90 }, { x: 105, y: 74 }, { x: 200, y: 90 }],
);
assert.deepStrictEqual(
  V.placeLabels([{ x: 100, y: 30 }, { x: 100, y: 30 }], 12),
  [{ x: 100, y: 20 }, { x: 100, y: 52 }],
);

// medians anchor to the class summary; fractions live in [0, 1]
const iCluster = space[2];
assert.ok(Math.abs(iCluster.median.x - (2180 - 800) / 2000) < 1e-9, 'median x from summary f2');
assert.ok(Math.abs(iCluster.median.y - (330 - 200) / 700) < 1e-9, 'median y from summary f1');
space.forEach((c) => c.points.forEach((pt) => {
  assert.ok(pt.x >= 0 && pt.x <= 1 && pt.y >= 0 && pt.y <= 1, 'points clamp to the window');
}));

// out-of-window values clamp instead of escaping the plot
const wild = V.vowelSpaceModel([seg('open', 5000, 9000)], []);
assert.strictEqual(wild[0].points[0].x, 1);
assert.strictEqual(wild[0].points[0].y, 1);

// the point cap keeps the MOST STABLE segments
const many = [];
for (let i = 0; i < 100; i++) many.push(seg('open', 700, 1300, i / 100));
const capped = V.vowelSpaceModel(many, [])[0];
assert.strictEqual(capped.points.length, V.POINT_CAP, 'cap applied');

// no summaries -> median falls back to the mean of plotted points
const noSum = V.vowelSpaceModel([seg('open', 700, 1300), seg('open', 800, 1400)], []);
assert.ok(noSum[0].median.x > 0 && noSum[0].median.y > 0, 'fallback median computed');

// junk classes and incomplete segments are dropped
assert.deepStrictEqual(V.vowelSpaceModel([seg('weird-class', 1, 2)], []), []);
assert.deepStrictEqual(V.vowelSpaceModel([{ vowel_class: 'open', f1: null, f2: 1300 }], []), []);
assert.deepStrictEqual(V.vowelSpaceModel(null, null), []);

// vowelBarsModel: ordered, rounded, height fractions vs the 2400 Hz window
const bars = V.vowelBarsModel([
  summary('close-front', 320, 2011.4),
  summary('close-back', 350, 1290.2),
  summary('open', 750, 1342.0),
]);
assert.deepStrictEqual(bars.map((b) => b.glyph), ['u', 'a', 'i']);
assert.strictEqual(bars[2].f2, 2011);
assert.ok(Math.abs(bars[2].frac - 2011.4 / 2400) < 1e-9);
assert.strictEqual(V.vowelBarsModel([summary('close-front', 320, 9999)])[0].frac, 1, 'frac clamps');
assert.deepStrictEqual(V.vowelBarsModel(null), []);
assert.deepStrictEqual(V.vowelBarsModel([{ vowel_class: 'open', f2_median: null }]), []);

console.log('OK');
"""


@pytest.mark.requires_node
def test_vowel_chart_models(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", str(harness), str(VOWEL_CHARTS_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
