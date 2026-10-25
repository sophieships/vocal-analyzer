"""Node-driven tests for home-math.ts's suggestedFocus: Home's focus card
states and advice from the shared band status with the served near margins.
Skips when node is unavailable."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

HOME_MATH_JS = Path("web/app/home-math.ts")

HARNESS = r"""
const assert = require('assert');
const [mathPath] = process.argv.slice(2);
global.window = undefined;
const M = require(require("path").resolve(mathPath));

// suggestedFocus: shared band status + advice. With a 1 ST margin the
// 165-255 band is near down to 165 / 2^(1/12) = 155.74 Hz.
var targets = { pitch: { low: 165, high: 255 } };
var margins = { pitch: 1 };
assert.deepStrictEqual(M.suggestedFocus(126, targets, margins), {
  state: 'out',
  message: 'Your pitch sits 39 Hz under your band.' +
    ' Practice gentle pitch slides into the band with live feedback.',
});
assert.deepStrictEqual(M.suggestedFocus(160, targets, margins), {
  state: 'near',
  message: 'Your pitch sits near your band, 5 Hz under.' +
    ' Practice gentle pitch slides into the band with live feedback.',
});
assert.strictEqual(M.suggestedFocus(160, targets).state, 'out', 'no margin -> outside');
assert.deepStrictEqual(M.suggestedFocus(300, targets, margins), {
  state: 'out', message: 'Your pitch sits 45 Hz over your band.',
});
assert.deepStrictEqual(M.suggestedFocus(200, targets, margins), {
  state: 'in',
  message: 'Your pitch sits inside your band. Try holding it steady across a longer reading.',
});
assert.strictEqual(M.suggestedFocus(165, targets).state, 'in', 'low edge is in band');
assert.strictEqual(M.suggestedFocus(null, targets).state, 'none', 'no pitch -> none');
assert.strictEqual(M.suggestedFocus(200, {}).state, 'none', 'no targets -> none');

console.log('OK');
"""


@pytest.mark.requires_node
def test_suggested_focus(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", "--import", "tsx", str(harness), str(HOME_MATH_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
