"""Node-driven unit tests for scrub-logic.js (the transport scrubber's keyboard
step/clamp math). Pins the seek behavior the role="slider" scrubber exposes to
keyboard users: arrows nudge ±1 s (±5 s with Shift), Home/End jump to the
bounds, every result is clamped to [0, duration], and a non-seek key returns
null so the caller leaves the event alone. Skips when node is unavailable.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

SCRUB_LOGIC_JS = Path("web/app/studio/scrub-logic.ts")

HARNESS = r"""
const fs = require('fs');
require(require.resolve('tsx/cjs', { paths: [process.cwd()] }));
const assert = require('assert');
const [p] = process.argv.slice(2);
global.window = undefined;
const chartModule = require(require("path").resolve(p));
const S = chartModule;
const seek = S.seekTimeFromKey;

// Arrow keys nudge ±1 s from the current time. Per the WAI-ARIA slider
// pattern, ArrowUp mirrors ArrowRight (increment) and ArrowDown mirrors
// ArrowLeft (decrement).
assert.strictEqual(seek('ArrowRight', false, 10, 60), 11, 'ArrowRight +1 s');
assert.strictEqual(seek('ArrowLeft', false, 10, 60), 9, 'ArrowLeft -1 s');
assert.strictEqual(seek('ArrowUp', false, 10, 60), 11, 'ArrowUp +1 s (slider increment)');
assert.strictEqual(seek('ArrowDown', false, 10, 60), 9, 'ArrowDown -1 s (slider decrement)');

// Shift widens the step to ±5 s.
assert.strictEqual(seek('ArrowRight', true, 10, 60), 15, 'Shift+ArrowRight +5 s');
assert.strictEqual(seek('ArrowLeft', true, 10, 60), 5, 'Shift+ArrowLeft -5 s');
assert.strictEqual(seek('ArrowUp', true, 10, 60), 15, 'Shift+ArrowUp +5 s');
assert.strictEqual(seek('ArrowDown', true, 10, 60), 5, 'Shift+ArrowDown -5 s');

// Home/End jump to the bounds regardless of Shift.
assert.strictEqual(seek('Home', false, 10, 60), 0, 'Home -> 0');
assert.strictEqual(seek('End', false, 10, 60), 60, 'End -> duration');
assert.strictEqual(seek('Home', true, 10, 60), 0, 'Shift+Home still -> 0');
assert.strictEqual(seek('End', true, 10, 60), 60, 'Shift+End still -> duration');

// Clamp at the low bound: stepping left from 0 (or near it) pins at 0, never
// negative — even with the wide Shift step.
assert.strictEqual(seek('ArrowLeft', false, 0, 60), 0, 'left at 0 pins at 0');
assert.strictEqual(seek('ArrowLeft', true, 3, 60), 0, 'Shift-left past 0 clamps to 0');

// Clamp at the high bound: stepping right past the end pins at duration.
assert.strictEqual(seek('ArrowRight', false, 60, 60), 60, 'right at end pins at duration');
assert.strictEqual(seek('ArrowRight', true, 58, 60), 60, 'Shift-right past end clamps to duration');

// Non-seek keys return null so the caller leaves the event alone (Tab works).
assert.strictEqual(seek('Tab', false, 10, 60), null, 'Tab is not a seek key');
assert.strictEqual(seek('a', false, 10, 60), null, 'letters are not seek keys');
assert.strictEqual(seek('PageUp', false, 10, 60), null, 'PageUp is not wired');

// Absent / NaN current-time or duration read as 0 (no NaN leaks out).
assert.strictEqual(seek('ArrowRight', false, NaN, 60), 1, 'NaN currentTime reads as 0');
assert.strictEqual(seek('End', false, 10, NaN), 0, 'NaN duration reads as 0');
assert.strictEqual(seek('ArrowRight', false, 5, 0), 0, 'zero duration clamps everything to 0');

console.log('OK');
"""


@pytest.mark.requires_node
def test_scrub_logic(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", str(harness), str(SCRUB_LOGIC_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
