"""Node-driven unit tests for home-math.js (the Home surface's pure math).

These guard the edge cases the live browser check can't reach: out-of-band
meter clamping, the all-equal-values trend y-scale guard (divide-by-zero), and
the suggested-focus thresholds. Skips when node is unavailable.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

HOME_MATH_JS = Path("src/vocal_analyzer/web/static/home-math.js")

HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const [mathPath] = process.argv.slice(2);
global.window = undefined;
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
  { sessions: 0, streakDays: 0, practicedSeconds: 0 }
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

console.log('OK');
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend JS tests")
def test_home_math(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", str(harness), str(HOME_MATH_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
