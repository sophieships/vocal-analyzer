"""Node-driven tests for practice-logic.ts's liveState: Practice's live pitch
verdict (in / near / out) through the shared band classifier with the served
pitch near margin and an exercise's tolerance. Skips without node."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

PRACTICE_LOGIC_JS = Path("web/app/practice-logic.ts")

HARNESS = r"""
const assert = require('assert');
const [p] = process.argv.slice(2);
global.window = undefined;
const L = require(require('path').resolve(p));

// liveState: the shared classifier with a 1 ST pitch margin. 145 / 2^(1/12)
// = 136.86 Hz and 175 * 2^(1/12) = 185.41 Hz bound the near zone.
const B = {low: 145, high: 175};
assert.strictEqual(L.liveState(160, B, 1), 'in', 'inside band');
assert.strictEqual(L.liveState(145, B, 1), 'in', 'low edge inclusive');
assert.strictEqual(L.liveState(175, B, 1), 'in', 'high edge inclusive');
assert.strictEqual(L.liveState(185, B, 1), 'near', 'within 1 ST over');
assert.strictEqual(L.liveState(186, B, 1), 'out', 'past 1 ST over');
assert.strictEqual(L.liveState(137, B, 1), 'near', 'within 1 ST under');
assert.strictEqual(L.liveState(136, B, 1), 'out', 'past 1 ST under');
assert.strictEqual(L.liveState(140, B), 'out', 'no margin: outside the band is out');
assert.strictEqual(L.liveState(null, B, 1), 'out', 'null is out');
for (const [pitch, expected] of [[56, 'near'], [56.2, 'near'], [55.99, 'out'],
  [59.5, 'near'], [60, 'in'], [60.5, 'in'], [80, 'in'], [80.5, 'near']]) {
  assert.strictEqual(L.liveState(pitch, {low: 60, high: 80}, 1, 2), expected);
}
// 85-155 Hz: 155 * 2^(1/12) = 164.22 Hz, so 164 is near and 200 is out.
assert.strictEqual(L.liveState(164, {low: 85, high: 155}, 1), 'near');
assert.strictEqual(L.liveState(200, {low: 85, high: 155}, 1), 'out');

console.log('OK');
"""


@pytest.mark.requires_node
def test_live_state(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", "--import", "tsx", str(harness), str(PRACTICE_LOGIC_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
