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
