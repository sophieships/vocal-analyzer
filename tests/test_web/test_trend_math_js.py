"""Node-driven unit tests for progress/trend-math.ts (the trend's pure math).

These guard the edge cases the live browser check can't reach: similarity
scales and optional similarity payload filtering. Skips when node is unavailable.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

TREND_MATH_JS = Path("web/app/progress/trend-math.ts")

HARNESS = r"""
const assert = require('assert');
const [mathPath] = process.argv.slice(2);
global.window = undefined;
const M = require(require("path").resolve(mathPath));

// similaritySeries: tolerates an absent payload and missing/malformed points,
// enforces cosine's [-1, 1] range, and sorts valid points oldest -> newest.
assert.deepStrictEqual(M.similaritySeries(null), [], 'absent trajectory -> empty series');
var similarity = M.similaritySeries({ points: [
  { session_id: 'new', label: 'New', timestamp: '2026-06-09T10:00:00Z', similarity: 0.91 },
  { session_id: 'old', label: 'Old', timestamp: '2026-05-01T10:00:00Z', similarity: 1.0 },
  { session_id: 'bad-time', timestamp: 'not-a-date', similarity: 0.8 },
  { session_id: 'bad-high', timestamp: '2026-05-02T10:00:00Z', similarity: 1.1 },
  { session_id: 'bad-string', timestamp: '2026-05-03T10:00:00Z', similarity: '0.8' },
  { session_id: 'bad-nan', timestamp: '2026-05-04T10:00:00Z', similarity: NaN },
  null,
] });
assert.deepStrictEqual(similarity.map(function (p) { return p.sessionId; }), ['old', 'new']);
assert.deepStrictEqual(similarity.map(function (p) { return p.v; }), [1.0, 0.91]);
var similarityEqual = M.similarityDomain([1, 1]);
assert.ok(similarityEqual.hi > similarityEqual.lo, 'equal similarity values retain a range');
assert.ok(similarityEqual.lo >= -1 && similarityEqual.hi <= 1, 'similarity domain is bounded');
var similarityMixed = M.similarityDomain([-0.9, 0.9]);
assert.deepStrictEqual(similarityMixed, { lo: -1, hi: 1 }, 'wide values clamp to cosine bounds');
// filterRecentPoints: keeps recent ISO timestamps, drops old + unparseable
var now = Date.parse('2026-06-09T00:00:00Z');
var pts = [
  { t: '2026-06-01T10:00:00Z', v: 1 },
  { t: '2026-04-01T10:00:00Z', v: 2 },
  { t: 'not-a-date', v: 3 },
];
var recent = M.filterRecentPoints(pts, 30, now);
assert.strictEqual(recent.length, 1, 'only the in-window point survives');
assert.strictEqual(recent[0].v, 1, 'kept the recent point');
assert.deepStrictEqual(M.filterRecentPoints(null, 30, now), [], 'null points -> []');

// median: middle value, even-length averages the two middles, empty -> null
assert.strictEqual(M.median([3, 1, 2]), 2, 'odd-length median');
assert.strictEqual(M.median([1, 2, 3, 4]), 2.5, 'even-length averages middles');
assert.strictEqual(M.median([]), null, 'empty -> null');
assert.strictEqual(M.median(null), null, 'null -> null');

// clusterPractice: per-day, per-exercise sessions. Two takes of the same
// exercise on the same day fold into ONE cluster (take count 2); a different
// exercise the same day is its own cluster; a different day is its own cluster.
// rec(id, ts, exercise, dur, pct, pitch, disp) keeps the fixtures short.
function iso(y, mo, d, h) { return new Date(y, mo, d, h == null ? 10 : h).toISOString(); }
function rec(id, ts, ex, dur, pct, pit, disp, extra) {
  var r = {
    id: id, timestamp: ts, exercise: ex, duration_seconds: dur,
    percent_in_target: pct, median_pitch_hz: pit, median_dispersion_hz: disp,
  };
  if (extra) Object.keys(extra).forEach(function (k) { r[k] = extra[k]; });
  return r;
}
var cpRecords = [
  rec('a1', iso(2026, 5, 10, 9), 'Glide', 60, 60, 180, 1200),
  rec('a2', iso(2026, 5, 10, 10), 'Glide', 40, 70, 190, 1220),
  rec('b1', iso(2026, 5, 10, 11), 'Stair', 30, 50, 175, null),
  rec('a0', iso(2026, 5, 3, 9), 'Glide', 50, 40, 160, 1100),
];
var clusters = M.clusterPractice(cpRecords);
assert.strictEqual(clusters.length, 3, 'day+exercise clusters: 2x Jun10 + 1x Jun3');
// Newest cluster first: the Stair take (11:00) is later than the Glide
// session's latest take (10:00), so Stair leads.
assert.strictEqual(clusters[0].exercise, 'Stair', 'newest cluster is the 11:00 Stair take');
function clusterFor(exercise, day) {
  return clusters.filter(function (c) {
    return c.exercise === exercise && c.dayKey === day;
  })[0];
}
var jun10 = new Date(2026, 5, 10).getFullYear() + '-5-10';
var jun3 = new Date(2026, 5, 3).getFullYear() + '-5-3';
var glideNew = clusterFor('Glide', jun10);
assert.strictEqual(glideNew.takeCount, 2, 'two same-day same-exercise takes fold into one');
assert.strictEqual(glideNew.totalSeconds, 100, 'total practiced time sums the takes');
assert.strictEqual(glideNew.medianPitchHz, 185, 'median pitch of {180,190} = 185');
assert.strictEqual(glideNew.medianPercentInTarget, 65, 'median % of {60,70} = 65');
assert.strictEqual(glideNew.bestPercentInTarget, 70, 'best % is the max take');
assert.strictEqual(glideNew.takes[0].id, 'a2', 'takes are newest-first within a cluster');
assert.strictEqual(clusterFor('Glide', jun3).takeCount, 1,
  'the Jun-3 Glide take is a session of its own');
var stair = clusterFor('Stair', jun10);
assert.strictEqual(stair.takeCount, 1, 'the lone Stair take is its own cluster');

// clusterPractice absorbs duplicate-heavy data: 30 identical dupes of one
// take collapse to a single cluster with a take count of 30, not 30 rows.
var dupes = [];
for (var i = 0; i < 30; i++) {
  dupes.push(rec('dup-' + i, iso(2026, 5, 12, 9), 'Glide', 42, 62, 188, null));
}
var dupClusters = M.clusterPractice(dupes);
assert.strictEqual(dupClusters.length, 1, 'duplicate records absorb into one cluster');
assert.strictEqual(dupClusters[0].takeCount, 30, 'the dupes count as takes, not rows');
assert.strictEqual(dupClusters[0].medianPercentInTarget, 62, 'identical dupes keep the median');

// Free practice (exercise null) clusters by day too, and is kept distinct
// from a named exercise on the same day.
var freeClusters = M.clusterPractice([
  rec('f1', iso(2026, 5, 14, 9), null, 30, 55, 170, null),
  rec('f2', iso(2026, 5, 14, 10), null, 30, 65, 180, null),
  rec('g1', iso(2026, 5, 14, 11), 'Glide', 30, 75, 190, null),
]);
assert.strictEqual(freeClusters.length, 2, 'free practice and a named exercise stay separate');
var freeCluster = freeClusters.filter(function (c) { return c.exercise === null; })[0];
assert.strictEqual(freeCluster.takeCount, 2, 'both free-practice takes fold together');

// clusterPractice tolerates PR-A-shaped records (self_rating / feedback_mode /
// stage_kind) AND legacy records without them — extra fields are ignored, so
// both shapes cluster identically. B must tolerate both by construction.
var mixedClusters = M.clusterPractice([
  rec('legacy', iso(2026, 5, 15, 9), 'Glide', 30, 60, 180, null),
  rec('pra', iso(2026, 5, 15, 10), 'Glide', 30, 80, 200, null, {
    self_rating: 4, feedback_mode: 'glance', stage_kind: 'drill',
  }),
]);
assert.strictEqual(mixedClusters.length, 1, 'records with/without PR-A fields cluster together');
assert.strictEqual(mixedClusters[0].takeCount, 2, 'both shapes count as takes');
assert.strictEqual(mixedClusters[0].medianPitchHz, 190, 'aggregation ignores the extra fields');

// Empty / junk input never throws.
assert.deepStrictEqual(M.clusterPractice(null), [], 'null -> []');
assert.deepStrictEqual(M.clusterPractice([]), [], 'empty -> []');
var undated = M.clusterPractice([rec('x', 'not-a-date', 'Glide', 30, 50, null, null)]);
assert.strictEqual(undated.length, 1, 'an undated record still clusters');
assert.strictEqual(undated[0].at, 0, 'an unparseable timestamp sorts to the end (at=0)');

// practiceSeries: one point per cluster (median for the channel), oldest ->
// newest, so it overlays the analyzed line on the same time axis.
var psClusters = M.clusterPractice([
  rec('s1', iso(2026, 5, 3, 9), 'Glide', 30, 50, 170, 1150),
  rec('s2', iso(2026, 5, 10, 9), 'Glide', 30, 60, 185, null),
]);
var pitchSeries = M.practiceSeries(psClusters, 'f0');
assert.strictEqual(pitchSeries.length, 2, 'both clusters have a median pitch');
assert.ok(pitchSeries[0].at < pitchSeries[1].at, 'series is oldest -> newest');
assert.strictEqual(pitchSeries[0].v, 170, 'earliest point is the Jun-3 median pitch');
assert.strictEqual(pitchSeries[1].v, 185, 'latest point is the Jun-10 median pitch');
// Live resonance is not comparable to the analyzed series, so the Resonance
// channel has no practice series even when takes carry a median dispersion;
// nor does any other channel without a practice equivalent.
assert.deepStrictEqual(M.practiceSeries(psClusters, 'formant_dispersion'), []);
assert.deepStrictEqual(M.practiceSeries(psClusters, 'pitch_expressiveness'), []);
assert.deepStrictEqual(M.practiceSeries(null, 'f0'), [], 'null clusters -> []');

// compareEligible: the "Hear your progress" hero entry is earned only by two
// analyzed sessions far enough apart (>=14 days) that the change is audible.
// Returns the EARLIEST vs LATEST ids (the widest arc) or null.
function sess(id, ts) { return { id: id, timestamp: ts }; }
var farApart = [
  sess('newest', iso(2026, 5, 20, 9)),
  sess('middle', iso(2026, 5, 10, 9)),
  sess('oldest', iso(2026, 5, 1, 9)),
];
assert.deepStrictEqual(M.compareEligible(farApart), { aId: 'oldest', bId: 'newest' },
  'earliest vs latest across a >14-day span');
// Exactly 14 days apart is eligible; 13 is not.
assert.deepStrictEqual(
  M.compareEligible([sess('a', iso(2026, 5, 1, 9)), sess('b', iso(2026, 5, 15, 9))]),
  { aId: 'a', bId: 'b' }, '14 days apart -> eligible');
assert.strictEqual(
  M.compareEligible([sess('a', iso(2026, 5, 1, 9)), sess('b', iso(2026, 5, 14, 9))]),
  null, '13 days apart -> not eligible');
// Fewer than two analyzed sessions -> null.
assert.strictEqual(M.compareEligible([sess('only', iso(2026, 5, 1, 9))]), null, 'one -> null');
assert.strictEqual(M.compareEligible([]), null, 'no sessions -> null');
// Sessions with an unparseable timestamp are ignored (can't place them on the arc).
assert.strictEqual(
  M.compareEligible([sess('a', 'not-a-date'), sess('b', iso(2026, 5, 20, 9))]),
  null, 'a lone datable session is not a pair');

console.log('OK');
"""


@pytest.mark.requires_node
def test_trend_math(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", "--import", "tsx", str(harness), str(TREND_MATH_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
