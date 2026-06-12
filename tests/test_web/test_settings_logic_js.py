"""Node-driven unit tests for settings-logic.js (the Settings surface math).

Covers band validation/clamping, the dispersion<->VTL conversion, and the
target_overrides diff — without a DOM. Skips without node.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

SETTINGS_LOGIC_JS = Path("src/vocal_analyzer/web/static/settings-logic.js")

HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const [p] = process.argv.slice(2);
global.window = undefined;
vm.runInThisContext(fs.readFileSync(p, 'utf8'), { filename: p });
const L = globalThis.vaSettingsLogic;

// validateBand
assert.deepStrictEqual(L.validateBand(145, 175), { ok: true, error: null });
assert.strictEqual(L.validateBand(175, 175).ok, false, 'low == high is invalid');
assert.strictEqual(L.validateBand(180, 175).ok, false, 'low > high is invalid');
assert.strictEqual(L.validateBand(NaN, 175).ok, false, 'NaN is invalid');
assert.strictEqual(L.validateBand(null, 175).ok, false, 'null is invalid');

// clamp / clampBand to the metric sanity domain
assert.strictEqual(L.clamp(50, 60, 400), 60, 'below min clamps up');
assert.strictEqual(L.clamp(500, 60, 400), 400, 'above max clamps down');
assert.deepStrictEqual(L.clampBand('pitch', 40, 999), { low: 60, high: 400 }, 'pitch dom');
assert.deepStrictEqual(L.clampBand('resonance', 100, 5000), { low: 700, high: 1800 }, 'res dom');
assert.deepStrictEqual(L.clampBand('zzz', 1, 2), { low: 1, high: 2 }, 'unknown passthrough');

// vtlCm: VTL = 17500 / dispersion_hz
assert.strictEqual(L.vtlCm(1750), 10, '1750 Hz -> 10 cm');
assert.strictEqual(L.vtlCm(1250), 14, '1250 Hz -> 14 cm');
assert.strictEqual(L.vtlCm(0), null, 'zero -> null');
assert.strictEqual(L.vtlCm(-5), null, 'negative -> null');
assert.strictEqual(L.vtlCm(NaN), null, 'NaN -> null');

// bandsEqual
assert.strictEqual(L.bandsEqual({ low: 1, high: 2 }, { low: 1, high: 2 }), true);
assert.strictEqual(L.bandsEqual({ low: 1, high: 2 }, { low: 1, high: 3 }), false);
assert.strictEqual(L.bandsEqual(null, null), true);

// diffOverrides: default-matching clears (null), edited sets, untargeted skipped
const defaults = { pitch: { low: 165, high: 255 }, resonance: { low: 1175, high: 1300 } };
const edited = { pitch: { low: 170, high: 260 }, resonance: { low: 1175, high: 1300 } };
const patch = L.diffOverrides(defaults, edited);
assert.deepStrictEqual(patch.pitch, { low: 170, high: 260 }, 'edited pitch is set');
assert.strictEqual(patch.resonance, null, 'unchanged resonance clears its override');
assert.ok(!('spectral_tilt' in patch), 'untargeted metric not present');

// diffOverrides edge cases: empty edited, incomplete band, no profile default
assert.deepStrictEqual(L.diffOverrides(defaults, {}), {}, 'empty edited -> empty patch');
assert.deepStrictEqual(
  L.diffOverrides(defaults, { pitch: { low: 170 } }), {}, 'incomplete band is skipped'
);
assert.deepStrictEqual(
  L.diffOverrides({}, { pitch: { low: 170, high: 260 } }),
  { pitch: { low: 170, high: 260 } },
  'no profile default -> set (not cleared)'
);

// effectiveBand: override wins when complete, else the default
assert.deepStrictEqual(
  L.effectiveBand({ low: 165, high: 255 }, { low: 170, high: 260 }),
  { low: 170, high: 260 },
  'complete override wins'
);
assert.deepStrictEqual(
  L.effectiveBand({ low: 165, high: 255 }, null),
  { low: 165, high: 255 },
  'no override falls back to default'
);
assert.deepStrictEqual(
  L.effectiveBand({ low: 165, high: 255 }, { low: 170 }),
  { low: 165, high: 255 },
  'partial override falls back to default'
);
assert.strictEqual(L.effectiveBand(null, null), null, 'nothing -> null');

// expressiveness domain: ST clamp guard + one-decimal-friendly step
assert.deepStrictEqual(L.clampBand('expressiveness', 0.1, 20), { low: 0.5, high: 12 });
assert.deepStrictEqual(L.clampBand('expressiveness', 2.5, 5), { low: 2.5, high: 5 });
assert.strictEqual(L.DOMAINS.expressiveness.unit, 'ST');

console.log('OK');
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend JS tests")
def test_settings_logic(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", str(harness), str(SETTINGS_LOGIC_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
