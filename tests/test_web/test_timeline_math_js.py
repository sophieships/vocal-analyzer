"""Node-driven unit tests for timeline-math.ts (pure contour smoothing).

Pins the behavior that makes the Studio timeline legible: time-windowed
moving-median smoothing (a spike flattens, nulls never gain voicing) and
short-gap bridging (phrases join into one stroke, real pauses stay broken).
Skips without node.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

TIMELINE_MATH_JS = Path("web/app/studio/timeline-math.ts")

HARNESS = r"""
const fs = require('fs');
require(require.resolve('tsx/cjs', { paths: [process.cwd()] }));
const assert = require('assert');
const [p] = process.argv.slice(2);
global.window = undefined;
const chartModule = require(require("path").resolve(p));
const M = chartModule;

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

// Both timeline surfaces share the same formant-dispersion derivation and
// smoothing pipeline (no compare-only math fork).
assert.deepStrictEqual(
  M.formantDispersion([[0, 500, 1500, 2500], [1, 600, 1600, null], [2, null, null, null]]),
  [[0, 1000], [1, null], [2, null]],
);
const prepared = M.smoothContours({
  pitch_contour: spiky,
  formant_tracks: [[0, 500, 1500, 2500], [0.01, 500, 1500, 4000], [0.02, 500, 1500, 2500]],
});
assert.strictEqual(prepared.pitch[2][1], 100, 'canonical pitch smoothing is applied');
assert.strictEqual(prepared.dispersion[1][1], 1000, 'canonical dispersion smoothing is applied');

// bucketCount: one shared render density (both surfaces derive their grid
// step from it, so neither can drift to a different contour resolution).
assert.strictEqual(M.bucketCount(350), 100, '350px / 3.5px per bucket');
assert.strictEqual(M.bucketCount(0), 2, 'degenerate widths floor at 2 buckets');

// resampleToGrid: buckets are anchored at t=0 (absolute), NOT at any view
// window — the anti-flicker invariant: a point's bucket never depends on
// where the view starts.
const grid = M.resampleToGrid([[0.31, 100], [0.99, 200], [1.01, 300]], 0.1);
assert.strictEqual(grid.step, 0.1);
assert.strictEqual(grid.values[3], 100, 't=0.31 lands in bucket 3');
assert.strictEqual(grid.values[9], 200, 't=0.99 lands in bucket 9');
assert.strictEqual(grid.values[10], 300, 't=1.01 lands in bucket 10');
assert.strictEqual(grid.values.length, 11, 'grid ends at the last data bucket');
assert.strictEqual(grid.values[5], null, 'empty buckets are gaps');

// resampleToGrid: median per bucket, nulls skipped.
const multi = M.resampleToGrid(
  [[0.01, 10], [0.02, 90], [0.03, 20], [0.04, null]], 0.1);
assert.strictEqual(multi.values[0], 20, 'bucket median, nulls skipped');

// resampleToGrid: degenerate inputs.
assert.deepStrictEqual(M.resampleToGrid([], 0.1).values, []);
assert.deepStrictEqual(M.resampleToGrid(null, 0.1).values, []);
assert.deepStrictEqual(M.resampleToGrid([[0, 1]], 0).values, []);

// peakEnvelope: min/max bracket every raw sample in the bucket (the
// waveform must not alias to whichever single sample a pan frame hits).
const wave = [0.1, -0.5, 0.3, 0.2, 0.9, -0.1, 0.0, 0.05];
const env = M.peakEnvelope(wave, 4, 1); // 4 samples per 1s bucket
assert.strictEqual(env.mins.length, 2);
assert.strictEqual(env.mins[0], -0.5);
assert.strictEqual(env.maxs[0], 0.3);
assert.strictEqual(env.mins[1], -0.1);
assert.strictEqual(env.maxs[1], 0.9);
assert.strictEqual(env.peak, 0.9, 'peak is the largest |sample|');

// peakEnvelope: degenerate inputs stay empty and silent.
assert.deepStrictEqual(M.peakEnvelope([], 4, 1).mins, []);
assert.strictEqual(M.peakEnvelope([0.5], 0, 1).peak, 0);
assert.strictEqual(M.peakEnvelope([0.5], 4, 0).peak, 0);

// niceTicks: round-number ticks spanning [lo, hi] (~count of them). A padded
// pitch range yields the prototype's 100/150/200/250.
assert.deepStrictEqual(M.niceTicks(80, 275, 4), [100, 150, 200, 250], 'pitch scale');
// A tick landing exactly on an endpoint is kept (float tolerance).
assert.deepStrictEqual(M.niceTicks(100, 300, 4), [100, 150, 200, 250, 300], 'endpoints kept');
// The 1/2/5/10 step ladder: only the x5 branch is exercised above. Pin each of
// the other rungs so a regression in the norm<1.5?1:norm<3?2:norm<7?5:10 pick
// is caught (raw = span/count selects the rung).
assert.deepStrictEqual(M.niceTicks(0, 4, 4), [0, 1, 2, 3, 4], 'raw 1 -> step 1');
assert.deepStrictEqual(M.niceTicks(0, 8, 4), [0, 2, 4, 6, 8], 'raw 2 -> step 2');
assert.deepStrictEqual(M.niceTicks(0, 32, 4), [0, 10, 20, 30], 'raw 8 (norm>=7) -> step 10');
// A large-magnitude range representative of the dispersion lane keeps the x5
// rung honest at mag=100 (raw 450 -> step 500).
assert.deepStrictEqual(
  M.niceTicks(800, 2600, 4), [1000, 1500, 2000, 2500], 'dispersion-lane scale'
);
// Degenerate inputs -> no ticks.
assert.deepStrictEqual(M.niceTicks(100, 100, 4), [], 'zero span -> none');
assert.deepStrictEqual(M.niceTicks(200, 100, 4), [], 'inverted -> none');
assert.deepStrictEqual(M.niceTicks(null, 300, 4), [], 'null lo -> none');
assert.deepStrictEqual(M.niceTicks(100, 300, 0), [], 'zero count -> none');

// axisTicks: coding ON -> reference band edges (labels priority-ordered so a
// band edge wins a collision); coding OFF -> neutral round numbers, same list
// for gridlines and labels.
const range = {
  masculine: { low: 90 }, androgynous: { low: 140 },
  feminine: { low: 165, high: 255 },
};
assert.deepStrictEqual(
  M.axisTicks(range, 80, 275, true),
  { ticks: [90, 140, 165, 255], labelOrder: [165, 255, 90, 140] },
  'coding on: reference edges'
);
const off = M.axisTicks(range, 80, 275, false);
assert.deepStrictEqual(off.ticks, [100, 150, 200, 250], 'coding off: neutral ticks');
assert.deepStrictEqual(off.labelOrder, off.ticks, 'coding off: labels == gridlines');
// A missing range (or coding off) always falls back to neutral ticks.
assert.deepStrictEqual(
  M.axisTicks(null, 80, 275, true).ticks, [100, 150, 200, 250],
  'no range -> neutral even with coding on'
);

// laneBounds: a contour outside the reference bands widens the lane scale
// instead of spilling past it; one inside leaves the band-derived scale alone.
const bandRange = {
  masculine: { low: 800, high: 1000 }, androgynous: { low: 1000, high: 1050 },
  feminine: { low: 1050, high: 1300 },
};
const inside = M.laneBounds(M.seriesExtent([[0, 900], [1, 1200]]), bandRange, null);
assert.ok(
  Math.abs(inside.low - 760) < 1e-9 && Math.abs(inside.high - 1340) < 1e-9,
  'bands set the scale'
);
const below = M.laneBounds(M.seriesExtent([[0, 600], [1, null], [2, 1100]]), bandRange, null);
assert.ok(below.low < 600 && below.high > 1300, 'a contour below the bands is on the scale');
const target = M.laneBounds([], bandRange, { low: 1250, high: 1500 });
assert.ok(target.high > 1500, 'the target band is on the scale');
assert.deepStrictEqual(M.seriesExtent([[0, null]]), [], 'no values -> empty extent');
assert.strictEqual(M.laneBounds([], null, null), null, 'nothing to scale');

// timeTicks: labels never repeat, whatever interval the width allows.
const views = [[0, 2, 330], [0, 4.4, 277], [0, 1, 900], [30, 42, 277], [0, 300, 900]];
for (const [start, end, width] of views) {
  const labels = M.timeTicks(start, end, width).map((t) => t.label);
  assert.ok(labels.length >= 2, `${start}-${end}s at ${width}px has labels`);
  assert.strictEqual(
    new Set(labels).size, labels.length, `${start}-${end}s at ${width}px: ${labels}`
  );
}
assert.deepStrictEqual(
  M.timeTicks(0, 1.6, 330).map((t) => t.label), ['0:00.0', '0:00.5', '0:01.0', '0:01.5'],
  'half-second ticks carry the tenth'
);
assert.deepStrictEqual(
  M.timeTicks(58, 62, 330).map((t) => t.label), ['0:58', '0:59', '1:00', '1:01', '1:02'],
  'whole-second ticks roll over the minute'
);

console.log('OK');
"""


@pytest.mark.requires_node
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


def test_three_four_and_two_formant_estimators_share_fixture():
    import json

    from vocal_analyzer.engine.formants import _compute_formant_dispersion_hz

    formants = [(400, 2000, 2800, None), (400, 2000, 2800, 3300), (400, 2000, None, None)]
    offline = [_compute_formant_dispersion_hz(f1=a, f2=b, f3=c, f4=d) for a, b, c, d in formants]
    script = (
        "require('tsx/cjs'); const chartModule = require('./" + str(TIMELINE_MATH_JS) + "');"
        "console.log(JSON.stringify(chartModule.formantDispersion("
        + json.dumps([[i, *row[:3]] for i, row in enumerate(formants)])
        + ")));"
    )
    contour = json.loads(subprocess.check_output(["node", "-e", script], text=True))
    assert offline == [1200, 950, None]
    assert [row[1] for row in contour] == [1200, 1200, None]
