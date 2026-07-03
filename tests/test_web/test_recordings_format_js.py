"""Node-driven unit tests for the shared recording-card formatters.

vaRecFormat is the single copy of the mm:ss / "Jun 7" / "Live session" /
"median N Hz" language rendered on Home rows, the Studio library rail, and
the Studio header. Before consolidation the three hand-copied sets had
drifted (null/negative durations, toFixed-vs-Math.round medians) — these
tests pin the one behavior. Skips without node.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

RECORDINGS_FORMAT_JS = Path("src/vocal_analyzer/web/static/recordings-format.js")

HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const [p] = process.argv.slice(2);
global.window = undefined;
vm.runInThisContext(fs.readFileSync(p, 'utf8'), { filename: p });
const F = globalThis.vaRecFormat;

// clock: mm:ss, negatives clamp (a drifted copy once rendered "-1:59"),
// null/NaN return null so each surface picks its own placeholder.
assert.strictEqual(F.clock(209), '3:29');
assert.strictEqual(F.clock(3.4), '0:03');
assert.strictEqual(F.clock(0), '0:00');
assert.strictEqual(F.clock(-119), '0:00', 'negative durations clamp to zero');
assert.strictEqual(F.clock(null), null);
assert.strictEqual(F.clock(NaN), null);

// dateLabel: month + day; the year only when it differs from today's.
const thisYear = new Date();
thisYear.setMonth(5, 7); // Jun 7 of the current year
assert.strictEqual(F.dateLabel(thisYear.toISOString()).includes('7'), true);
assert.strictEqual(
  F.dateLabel(thisYear.toISOString()).includes(String(thisYear.getFullYear())),
  false,
  'current year is omitted'
);
assert.strictEqual(F.dateLabel('2001-06-07T12:00:00Z').includes('2001'), true);
assert.strictEqual(F.dateLabel('not a date'), null);
assert.strictEqual(F.dateLabel(null), null);

// displayName: label > filename > id; live-mic takes fold to "Live session".
assert.strictEqual(F.displayName({ label: 'Morning read' }), 'Morning read');
assert.strictEqual(F.displayName({ filename: 'take2.wav', id: 'x' }), 'take2.wav');
assert.strictEqual(F.displayName({ id: 'abc123' }), 'abc123');
assert.strictEqual(F.displayName({ filename: 'realtime-session.wav' }), 'Live session');
assert.strictEqual(F.displayName(null), '');

// medianHz: one rounding rule (Math.round) for every surface.
assert.strictEqual(F.medianHz(189.2), 'median 189 Hz');
assert.strictEqual(F.medianHz(140.5), 'median 141 Hz', 'half rounds up everywhere');
assert.strictEqual(F.medianHz(null), null);
assert.strictEqual(F.medianHz(NaN), null);

console.log('OK');
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend JS tests")
def test_recordings_format(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", str(harness), str(RECORDINGS_FORMAT_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
