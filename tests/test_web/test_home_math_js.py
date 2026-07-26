"""Node-driven unit tests for home-math.js (the Home surface's pure math).

These guard the edge cases the live browser check can't reach: out-of-band
meter clamping, all-equal trend scales, optional similarity payload filtering,
and the suggested-focus thresholds. Skips when node is unavailable.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

HOME_MATH_JS = Path("src/vocal_analyzer/web/static/home-math.js")
HOME_LOGIC_JS = Path("src/vocal_analyzer/web/static/home-logic.js")

HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const [mathPath, logicPath] = process.argv.slice(2);
global.window = undefined;
// home-logic loads first: mergedActivity delegates its session-id resolution
// to vaHomeLogic.linkedSessionId (with an inline fallback if it is absent), so
// loading it here exercises the real integration rather than the fallback.
vm.runInThisContext(fs.readFileSync(logicPath, 'utf8'), { filename: logicPath });
vm.runInThisContext(fs.readFileSync(mathPath, 'utf8'), { filename: mathPath });
const M = globalThis.vaHomeMath;

// ledFraction: clamps, handles null/NaN/empty range
assert.strictEqual(M.ledFraction(150, 100, 200), 0.5, 'mid');
assert.strictEqual(M.ledFraction(50, 100, 200), 0, 'below clamps to 0');
assert.strictEqual(M.ledFraction(300, 100, 200), 1, 'above clamps to 1');
assert.strictEqual(M.ledFraction(null, 100, 200), 0, 'null -> 0');
assert.strictEqual(M.ledFraction(NaN, 100, 200), 0, 'NaN -> 0');
assert.strictEqual(M.ledFraction(150, 100, 100), 0, 'empty range -> 0');

// trendDomain: all-equal values must not produce a zero range (no NaN y-scale)
var dEqual = M.trendDomain([140, 140, 140], null);
assert.ok(dEqual.hi > dEqual.lo, 'all-equal values still span a finite range');
assert.strictEqual(dEqual.hi - dEqual.lo, 20, 'all-equal falls back to ±10 pad');
// band expands the domain to include the target band
var dBand = M.trendDomain([140, 150], [165, 255]);
assert.ok(dBand.lo < 140 && dBand.hi > 255, 'domain includes the target band');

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
var trajectory = {
  reference: { kind: 'earliest_session', id: 'baseline' },
  points: [
    { session_id: 'baseline', similarity: 1 },
    { session_id: 'later', similarity: 0.9 },
  ],
};
assert.strictEqual(
  M.pruneSimilarityTrajectory(trajectory, 'baseline'), null,
  'deleting the self-reference clears scores until the server re-anchors them');
var prunedTrajectory = M.pruneSimilarityTrajectory(trajectory, 'later');
assert.deepStrictEqual(
  prunedTrajectory.points.map(function (p) { return p.session_id; }), ['baseline'],
  'deleting a non-reference take immediately removes its point');
assert.strictEqual(
  M.pruneSimilarityTrajectory(trajectory, null), trajectory,
  'record-only deletion leaves trajectory state untouched');

// suggestedFocus: thresholds + messages
var targets = { pitch: { low: 165, high: 255 } };
assert.strictEqual(M.suggestedFocus(126, targets).state, 'below', 'below band');
assert.strictEqual(M.suggestedFocus(126, targets).delta, 39, 'below delta');
assert.strictEqual(M.suggestedFocus(300, targets).state, 'above', 'above band');
assert.strictEqual(M.suggestedFocus(200, targets).state, 'in', 'in band');
assert.strictEqual(M.suggestedFocus(165, targets).state, 'in', 'low edge is in band');
assert.strictEqual(M.suggestedFocus(null, targets).state, 'none', 'no pitch -> none');
assert.strictEqual(M.suggestedFocus(200, {}).state, 'none', 'no targets -> none');

// deltaDirection: goal-direction semantics, not arrow shape (review U1)
var band = [165, 255];
assert.strictEqual(M.deltaDirection(10, 150, band), 'good', 'rising toward band from below');
assert.strictEqual(M.deltaDirection(-17, 126, band), 'bad', 'falling away below band');
assert.strictEqual(M.deltaDirection(5, 250, band), 'neutral', 'moving within the band');
assert.strictEqual(M.deltaDirection(-10, 260, band), 'good', 'falling toward band from above');
assert.strictEqual(M.deltaDirection(10, 270, band), 'bad', 'rising away above band');
assert.strictEqual(M.deltaDirection(-20, 250, band), 'good', 'entering the band from above');
assert.strictEqual(M.deltaDirection(0.01, 150, band), 'neutral', 'sub-threshold change is steady');
assert.strictEqual(M.deltaDirection(10, 150, null), 'neutral', 'no band -> neutral');
assert.strictEqual(M.deltaDirection(null, 150, band), 'neutral', 'no delta -> neutral');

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

// mergedActivity: sessions + practice records interleave newest-first; this
// list is the only surface saved practice appears on (recent_practice block
// retired), so the merge ordering is contract, not cosmetics.
var sessions = [
  { id: 's-old', timestamp: '2026-06-01T10:00:00Z' },
  { id: 's-new', timestamp: '2026-06-09T10:00:00Z' },
];
var practice = [
  { id: 'p-mid', timestamp: '2026-06-05T10:00:00Z' },
  { id: 'p-bad', timestamp: 'not-a-date' },
];
var merged = M.mergedActivity(sessions, practice);
assert.deepStrictEqual(
  merged.map(function (e) { return e.item.id; }),
  ['s-new', 'p-mid', 's-old', 'p-bad'],
  'newest first, practice interleaved, unparseable timestamps sink'
);
assert.deepStrictEqual(
  merged.map(function (e) { return e.kind; }),
  ['session', 'practice', 'session', 'practice'],
  'each entry says which renderer it needs'
);
assert.strictEqual(M.mergedActivity(sessions, null).length, 2, 'no practice -> sessions only');
assert.strictEqual(M.mergedActivity(null, practice).length, 2, 'no sessions -> practice only');
assert.deepStrictEqual(M.mergedActivity(null, null), [], 'nothing -> empty');

// mergedActivity dedupe: a practice record that saved a full analysis claims
// its session — one take, one row. The practice row carries the session id;
// dangling/unready ids resolve to null and claim nothing.
var linkedSessions = [
  { id: 's-take', timestamp: '2026-06-09T10:00:00Z' },
  { id: 's-upload', timestamp: '2026-06-08T10:00:00Z' },
];
var linkedPractice = [
  { id: 'p-linked', timestamp: '2026-06-09T10:00:05Z', session_id: 's-take' },
  { id: 'p-dangling', timestamp: '2026-06-07T10:00:00Z', session_id: 's-deleted' },
];
var dedup = M.mergedActivity(linkedSessions, linkedPractice);
assert.deepStrictEqual(
  dedup.map(function (e) { return e.item.id; }),
  ['p-linked', 's-upload', 'p-dangling'],
  'the linked practice row replaces its bare session row'
);
assert.strictEqual(dedup[0].sessionId, 's-take', 'linked practice row carries its session id');
assert.strictEqual(dedup[1].sessionId, 's-upload', 'session rows carry their own id');
assert.strictEqual(dedup[2].sessionId, null, 'a dangling session_id resolves to null');
// An unresolved session_id is surfaced as pendingSessionId so the caller can
// probe the job (still analyzing vs truly dangling) — the stale "just
// analyzed but no Open in Studio" card came from conflating the two.
assert.strictEqual(dedup[2].pendingSessionId, 's-deleted', 'unresolved id exposed for probing');
assert.strictEqual(dedup[0].pendingSessionId, null, 'linked rows have nothing to probe');
assert.strictEqual(dedup[1].pendingSessionId, undefined, 'session rows carry no pending id');

// monthStats: counts the deduped activity stream, practice time, and the
// day streak (with one day of grace before today's first practice).
var NOW = new Date(2026, 5, 11, 12).getTime(); // local Jun 11 2026, noon
function iso(y, mo, d, h) { return new Date(y, mo, d, h == null ? 10 : h).toISOString(); }
var msSessions = [
  { id: 's1', timestamp: iso(2026, 5, 10) },      // June, yesterday
  { id: 's2', timestamp: iso(2026, 5, 9) },       // June
  { id: 's3', timestamp: iso(2026, 4, 28) },      // May -> not this month
];
var msPractice = [
  { id: 'p1', timestamp: iso(2026, 5, 10, 18), duration_seconds: 600 },           // June
  // claims s2:
  { id: 'p2', timestamp: iso(2026, 5, 9, 18), duration_seconds: 300, session_id: 's2' },
  { id: 'p3', timestamp: iso(2026, 4, 28, 18), duration_seconds: 900 },           // May
];
var stats = M.monthStats(msSessions, msPractice, NOW);
// June entries after dedupe: s1, p1, p2 (s2 folded into p2) = 3
assert.strictEqual(stats.sessions, 3, 'this-month count uses the deduped stream');
assert.strictEqual(stats.practicedSeconds, 900, 'June practice time only (600 + 300)');
// practicedDays: the two June practice days (Jun 9 via p2, Jun 10 via p1),
// sorted; the May practice (p3) is out of month, the bare session s1 is not
// a practice entry. daysInMonth is June's length (30).
assert.deepStrictEqual(stats.practicedDays, [9, 10], 'practiced days this month, sorted');
assert.strictEqual(stats.daysInMonth, 30, 'June has 30 days');
// activity on Jun 9 + Jun 10, nothing today -> grace day keeps the streak at 2
assert.strictEqual(stats.streakDays, 2, 'unbroken run through yesterday still counts');

// activity today extends the streak; a gap breaks it
var todayStats = M.monthStats([{ id: 't', timestamp: iso(2026, 5, 11) }], [], NOW);
assert.strictEqual(todayStats.streakDays, 1, 'today alone -> streak 1');
var gap = M.monthStats([{ id: 'g', timestamp: iso(2026, 5, 8) }], [], NOW);
assert.strictEqual(gap.streakDays, 0, 'no activity today or yesterday -> streak 0');

// empty / junk input
assert.deepStrictEqual(
  M.monthStats(null, null, NOW),
  { sessions: 0, streakDays: 0, practicedSeconds: 0, practicedDays: [], daysInMonth: 30 }
);
assert.strictEqual(
  M.monthStats([{ id: 'x', timestamp: 'not-a-date' }], [], NOW).sessions, 0,
  'unparseable timestamps never count'
);

// monthStats year guard: the same calendar month a year earlier must not count
var lastYear = M.monthStats(
  [{ id: 'old', timestamp: iso(2025, 5, 10) }],
  [{ id: 'oldp', timestamp: iso(2025, 5, 10, 18), duration_seconds: 500 }],
  NOW
);
assert.strictEqual(lastYear.sessions, 0, 'June 2025 is not "this month" in June 2026');
assert.strictEqual(lastYear.practicedSeconds, 0, 'old practice time does not count');
assert.deepStrictEqual(lastYear.practicedDays, [], 'last-year practice is out of this month');

// practicedDays counts practice entries only — an analysis-only day is not a
// practiced day, and out-of-month practice is excluded (the consistency row).
var practicedScope = M.monthStats(
  [{ id: 'anaOnly', timestamp: iso(2026, 5, 5) }],                    // analysis, Jun 5
  [{ id: 'pp', timestamp: iso(2026, 5, 6, 9), duration_seconds: 100 }],  // practice, Jun 6
  NOW
);
assert.deepStrictEqual(practicedScope.practicedDays, [6], 'only practice days count');

// streak across a month boundary (the setDate rollover is load-bearing)
var JULY1 = new Date(2026, 6, 1, 12).getTime();
var boundary = M.monthStats(
  [{ id: 'b1', timestamp: iso(2026, 5, 30) }, { id: 'b2', timestamp: iso(2026, 5, 29) }],
  [],
  JULY1
);
assert.strictEqual(boundary.streakDays, 2, 'streak walks back across the month edge');

// a duration-less practice record must not NaN the practiced sum
var noDur = M.monthStats(
  [],
  [
    { id: 'd1', timestamp: iso(2026, 5, 10, 9), duration_seconds: 240 },
    { id: 'd2', timestamp: iso(2026, 5, 10, 10) },
  ],
  NOW
);
assert.strictEqual(noDur.practicedSeconds, 240, 'missing duration contributes 0, not NaN');

// bandRelation: the hero subline's below/in/above arithmetic
assert.deepStrictEqual(M.bandRelation(126, [145, 175]), { state: 'below', delta: 19 });
assert.deepStrictEqual(M.bandRelation(160, [145, 175]), { state: 'in', delta: 0 });
assert.deepStrictEqual(M.bandRelation(190, [145, 175]), { state: 'above', delta: 15 });
assert.strictEqual(M.bandRelation(null, [145, 175]), null, 'no value -> null');
assert.strictEqual(M.bandRelation(126, null), null, 'no band -> null');

// practicedLabel: minutes under an hour, hours:minutes (zero-padded) after
assert.strictEqual(M.practicedLabel(0), '0m');
assert.strictEqual(M.practicedLabel(45), '0m', 'sub-minute floors at 0m');
assert.strictEqual(M.practicedLabel(2280), '38m');
assert.strictEqual(M.practicedLabel(3570), '1:00', '59.5 min rounds to the hour');
assert.strictEqual(M.practicedLabel(9600), '2:40');
assert.strictEqual(M.practicedLabel(7500), '2:05', 'minutes zero-pad');
assert.strictEqual(M.practicedLabel(null), '0m');

// median: middle value, even-length averages the two middles, empty -> null
assert.strictEqual(M.median([3, 1, 2]), 2, 'odd-length median');
assert.strictEqual(M.median([1, 2, 3, 4]), 2.5, 'even-length averages middles');
assert.strictEqual(M.median([]), null, 'empty -> null');
assert.strictEqual(M.median(null), null, 'null -> null');

// clusterPractice: per-day, per-exercise sessions. Two takes of the same
// exercise on the same day fold into ONE cluster (take count 2); a different
// exercise the same day is its own cluster; a different day is its own cluster.
// rec(id, ts, exercise, dur, pct, pitch, disp) keeps the fixtures short.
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
assert.strictEqual(glideNew.medianDispersionHz, 1210, 'median dispersion {1200,1220} = 1210');
assert.strictEqual(glideNew.medianPercentInTarget, 65, 'median % of {60,70} = 65');
assert.strictEqual(glideNew.bestPercentInTarget, 70, 'best % is the max take');
assert.strictEqual(glideNew.takes[0].id, 'a2', 'takes are newest-first within a cluster');
// Delta vs the previous same-exercise session (Jun 3 Glide median % = 40)
assert.strictEqual(glideNew.deltaPercentInTarget, 25, 'Jun-10 Glide 65% up 25 from Jun-3 40%');
// The oldest Glide session has no earlier same-exercise cluster -> no delta.
var glideOld = clusterFor('Glide', jun3);
assert.strictEqual(glideOld.deltaPercentInTarget, null, 'first session of an exercise: no delta');
// A single Stair session: no earlier Stair cluster, dispersion absent -> null.
var stair = clusterFor('Stair', jun10);
assert.strictEqual(stair.takeCount, 1, 'the lone Stair take is its own cluster');
assert.strictEqual(stair.medianDispersionHz, null, 'no dispersion samples -> null (no fake 0)');
assert.strictEqual(stair.deltaPercentInTarget, null, 'the only Stair session carries no delta');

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
// Resonance: only the cluster that carried a dispersion sample contributes.
var dispSeries = M.practiceSeries(psClusters, 'formant_dispersion');
assert.strictEqual(dispSeries.length, 1, 'only the cluster with dispersion is plotted');
assert.strictEqual(dispSeries[0].v, 1150, 'dispersion point uses the median dispersion');
// A channel with no practice equivalent yields no series (analyzed line only).
assert.deepStrictEqual(M.practiceSeries(psClusters, 'pitch_expressiveness'), []);
assert.deepStrictEqual(M.practiceSeries(null, 'f0'), [], 'null clusters -> []');

// practiceTrend: an HONEST hero-subline read — a claim only with 3+ practice
// sessions whose medians moved a meaningful amount toward the band.
var trendBand = [165, 255];
// Three Glide sessions climbing from below the band into it (150 -> 158 -> 168).
var rising = M.clusterPractice([
  rec('t1', iso(2026, 5, 1, 9), 'Glide', 30, 40, 150, null),
  rec('t2', iso(2026, 5, 8, 9), 'Glide', 30, 50, 158, null),
  rec('t3', iso(2026, 5, 15, 9), 'Glide', 30, 60, 168, null),
]);
var trend = M.practiceTrend(rising, trendBand);
assert.ok(trend, 'three sessions trending toward band -> a claim');
assert.strictEqual(trend.rising, true, 'medians climbed');
assert.strictEqual(trend.movedHz, 15, 'moved 15 Hz toward band (dist 15 -> 0)');
assert.strictEqual(trend.spanDays, 14, 'span from the oldest to newest session');
// Fewer than three sessions: no claim on sparse data.
var sparse = M.clusterPractice([
  rec('u1', iso(2026, 5, 1, 9), 'Glide', 30, 40, 150, null),
  rec('u2', iso(2026, 5, 8, 9), 'Glide', 30, 50, 168, null),
]);
assert.strictEqual(M.practiceTrend(sparse, trendBand), null, 'under 3 sessions -> no claim');
// Flat medians already in band: no meaningful movement -> no claim.
var flat = M.clusterPractice([
  rec('v1', iso(2026, 5, 1, 9), 'Glide', 30, 70, 200, null),
  rec('v2', iso(2026, 5, 8, 9), 'Glide', 30, 70, 201, null),
  rec('v3', iso(2026, 5, 15, 9), 'Glide', 30, 70, 200, null),
]);
assert.strictEqual(M.practiceTrend(flat, trendBand), null, 'flat in-band medians -> no claim');
// Moving AWAY from the band never produces a (falsely encouraging) claim.
var away = M.clusterPractice([
  rec('w1', iso(2026, 5, 1, 9), 'Glide', 30, 70, 200, null),
  rec('w2', iso(2026, 5, 8, 9), 'Glide', 30, 60, 190, null),
  rec('w3', iso(2026, 5, 15, 9), 'Glide', 30, 40, 150, null),
]);
assert.strictEqual(M.practiceTrend(away, trendBand), null, 'movement away from band -> no claim');
// No band to relate to -> no claim.
assert.strictEqual(M.practiceTrend(rising, null), null, 'no band -> no claim');

// Descending TOWARD the band from above is progress too (the 'eased' arm):
// 290 -> 270 -> 258 with band [165,255] moves dist 35 -> 3.
var easing = M.clusterPractice([
  rec('e1', iso(2026, 5, 1, 9), 'Glide', 30, 40, 290, null),
  rec('e2', iso(2026, 5, 8, 9), 'Glide', 30, 50, 270, null),
  rec('e3', iso(2026, 5, 15, 9), 'Glide', 30, 60, 258, null),
]);
var eased = M.practiceTrend(easing, trendBand);
assert.ok(eased, 'descending toward band -> a claim');
assert.strictEqual(eased.rising, false, 'medians eased down, not climbed');
assert.strictEqual(eased.movedHz, 32, 'moved 32 Hz toward band (dist 35 -> 3)');

// The trend window: only the most recent TREND_WINDOW (6) sessions inform
// the claim. Eight sessions where the oldest two sat IN band (dist 0) and
// the recent six climb from far below: comparing against the full history
// would read as movement AWAY (0 -> 5) and claim nothing, so a claim here
// proves the window is applied.
var windowed = M.clusterPractice([
  rec('x1', iso(2026, 5, 1, 9), 'Glide', 30, 70, 200, null),
  rec('x2', iso(2026, 5, 2, 9), 'Glide', 30, 70, 200, null),
  rec('x3', iso(2026, 5, 3, 9), 'Glide', 30, 40, 120, null),
  rec('x4', iso(2026, 5, 4, 9), 'Glide', 30, 42, 130, null),
  rec('x5', iso(2026, 5, 5, 9), 'Glide', 30, 44, 140, null),
  rec('x6', iso(2026, 5, 6, 9), 'Glide', 30, 46, 150, null),
  rec('x7', iso(2026, 5, 7, 9), 'Glide', 30, 48, 155, null),
  rec('x8', iso(2026, 5, 8, 9), 'Glide', 30, 50, 160, null),
]);
var windowTrend = M.practiceTrend(windowed, trendBand);
assert.ok(windowTrend, 'the recent-six window climbs toward band -> a claim');
assert.strictEqual(windowTrend.movedHz, 40, 'window compares day 3 (dist 45) to day 8 (dist 5)');
assert.strictEqual(windowTrend.spanDays, 5, 'span covers the window, not the full history');
assert.strictEqual(windowTrend.count, 6, 'the claim reports the window size');

// The 5 Hz noise floor is inclusive: exactly 5 Hz of movement claims,
// anything under it does not.
var atFloor = M.practiceTrend(M.clusterPractice([
  rec('f1', iso(2026, 5, 1, 9), 'Glide', 30, 40, 155, null),
  rec('f2', iso(2026, 5, 8, 9), 'Glide', 30, 45, 157, null),
  rec('f3', iso(2026, 5, 15, 9), 'Glide', 30, 50, 160, null),
]), trendBand);
assert.ok(atFloor && atFloor.movedHz === 5, 'exactly 5 Hz toward band still claims');
var underFloor = M.practiceTrend(M.clusterPractice([
  rec('f4', iso(2026, 5, 1, 9), 'Glide', 30, 40, 160, null),
  rec('f5', iso(2026, 5, 8, 9), 'Glide', 30, 45, 162, null),
  rec('f6', iso(2026, 5, 15, 9), 'Glide', 30, 50, 164, null),
]), trendBand);
assert.strictEqual(underFloor, null, 'under 5 Hz of movement is noise, not a trend');

// Delta chains through consecutive same-exercise sessions: with three Glide
// sessions (pct medians 40 -> 50 -> 65), the middle compares to the FIRST
// and the newest compares to the MIDDLE (not to the first).
var chain = M.clusterPractice([
  rec('c1', iso(2026, 5, 1, 9), 'Glide', 30, 40, 170, null),
  rec('c2', iso(2026, 5, 2, 9), 'Glide', 30, 50, 175, null),
  rec('c3', iso(2026, 5, 3, 9), 'Glide', 30, 65, 180, null),
]);
assert.strictEqual(chain[0].deltaPercentInTarget, 15, 'newest delta vs the middle session (65-50)');
assert.strictEqual(chain[1].deltaPercentInTarget, 10, 'middle delta vs the first session (50-40)');
assert.strictEqual(chain[2].deltaPercentInTarget, null, 'the first session has no delta');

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
def test_home_math(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", str(harness), str(HOME_MATH_JS), str(HOME_LOGIC_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
