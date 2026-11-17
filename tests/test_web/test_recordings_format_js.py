"""Node-driven unit tests for the shared recording-card formatters.

recordings-format.ts is the single copy of the mm:ss / "Jun 7" / "Live take" /
"median N Hz" language rendered in the Recordings library's rows and
the reading's header. Before consolidation the three hand-copied sets had
drifted (null/negative durations, toFixed-vs-Math.round medians) — these
tests pin the one behavior. Skips without node.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

RECORDINGS_FORMAT_JS = Path("web/app/recordings-format.ts")

HARNESS = r"""
const assert = require('assert');
const [p] = process.argv.slice(2);
global.window = undefined;
const F = require(require("path").resolve(p));

// clock: mm:ss, negatives clamp (a drifted copy once rendered "-1:59"),
// null/NaN return null so each surface picks its own placeholder.
assert.strictEqual(F.clock(209), '3:29');
assert.strictEqual(F.clock(3.4), '0:03');
assert.strictEqual(F.clock(0), '0:00');
assert.strictEqual(F.clock(-119), '0:00', 'negative durations clamp to zero');
assert.strictEqual(F.clock(null), null);
assert.strictEqual(F.clock(NaN), null);

// clockSpan: a row's range, one time when both ends read the same second.
assert.strictEqual(F.clockSpan(227, 232.4), '3:47\u20133:52');
assert.strictEqual(F.clockSpan(9.1, 9.4), '0:09', 'a phrase inside one second');
assert.strictEqual(F.clockSpan(30, 48, ' to '), '0:30 to 0:48');

// dateLabel: month first; the year only when it differs from today's.
const thisYear = new Date();
thisYear.setMonth(5, 7); // Jun 7 of the current year, local noon
thisYear.setHours(12);
assert.strictEqual(F.dateLabel(thisYear), 'Jun 7', 'current year is omitted');
assert.strictEqual(F.dateLabel(new Date(2001, 5, 7, 12)), 'Jun 7, 2001');
assert.strictEqual(F.dateLabel('not a date'), null);
assert.strictEqual(F.dateLabel(null), null);

// dateTimeLabel: the date, then the time of day.
const evening = new Date(thisYear); evening.setHours(19, 42);
assert.strictEqual(F.dateTimeLabel(evening), 'Jun 7, 7:42 pm');
assert.strictEqual(F.dateTimeLabel(new Date(2001, 5, 7, 9, 5)), 'Jun 7, 2001, 9:05 am');
assert.strictEqual(F.dateTimeLabel('not a date'), null);

// displayName: a practice take reads as its exercise, an upload as its file name without the
// extension, a saved live-mic take as "Live session"; any other label reads as written.
const name = (label, filename) => F.displayName({ label, filename });
const live = 'realtime-session.wav';
const reading = '2026.01.05.demo_reading.wav';
assert.strictEqual(name('Morning read', 'take2.wav'), 'Morning read');
assert.strictEqual(F.displayName({ filename: 'take2.wav', id: 'x' }), 'take2');
assert.strictEqual(name(reading, reading), '2026.01.05.demo_reading');
assert.strictEqual(name('Voice memo.M4A', 'Voice memo.M4A'), 'Voice memo');
assert.strictEqual(name(null, 'notes.txt'), 'notes.txt', 'only an audio extension goes');
assert.strictEqual(name('gone.wav', null), 'gone', 'a label that is a file name');
assert.strictEqual(F.displayName({ id: 'abc123' }), 'abc123');
assert.strictEqual(name(null, live), 'Live take');
assert.strictEqual(name(live, live), 'Live take');
assert.strictEqual(name('Practice — free practice', live), 'Free practice');
assert.strictEqual(name('Practice — Warmup — straw hum', live), 'Warmup, straw hum');
assert.strictEqual(name('Warmup, straw hum', live), 'Warmup, straw hum');
assert.strictEqual(F.displayName(null), '');


// exerciseName: what a practice take is named after; no exercise is free practice.
assert.strictEqual(F.exerciseName('Warmup — straw hum'), 'Warmup, straw hum');
assert.strictEqual(F.exerciseName('Pitch glide'), 'Pitch glide');
// Takes saved before the titles moved to sentence case keep the old title and show the new one.
assert.strictEqual(F.exerciseName('Constant Pitch'), 'Constant pitch');
assert.strictEqual(F.exerciseName('Pitch Glide'), 'Pitch glide');
assert.strictEqual(F.exerciseName('Pitch Stair'), 'Pitch stair');
assert.strictEqual(F.exerciseName('Intonation Arc'), 'Intonation arc');
assert.strictEqual(F.exerciseName('Resonance Target'), 'Resonance target');
assert.strictEqual(name('Practice — Constant Pitch', live), 'Constant pitch');
assert.strictEqual(F.exerciseName(null), 'Free practice');
assert.strictEqual(F.exerciseName(undefined), 'Free practice');

// recordingWhen: the date and the length shown beside the name, never inside it.
assert.deepStrictEqual(F.recordingWhen({ timestamp: thisYear, duration_seconds: 339.78 }),
  { date: 'Jun 7', length: '5:40' });
const in2001 = new Date(2001, 5, 7, 12);
assert.deepStrictEqual(F.recordingWhen({ timestamp: in2001, duration_seconds: 66.8 }),
  { date: 'Jun 7, 2001', length: '1:07' });
assert.deepStrictEqual(F.recordingWhen({}), { date: null, length: null });

// medianHz: one rounding rule (Math.round) for every surface.
assert.strictEqual(F.medianHz(189.2), 'median 189 Hz');
assert.strictEqual(F.medianHz(140.5), 'median 141 Hz', 'half rounds up everywhere');
assert.strictEqual(F.medianHz(null), null);
assert.strictEqual(F.medianHz(NaN), null);

console.log('OK');
"""


@pytest.mark.requires_node
def test_recordings_format(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", "--import", "tsx", str(harness), str(RECORDINGS_FORMAT_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
