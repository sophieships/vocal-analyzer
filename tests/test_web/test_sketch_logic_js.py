"""Node-driven checks of the Studio sketch panel model in sketch-logic.ts. Skips without node."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

SKETCH_LOGIC_TS = Path("web/app/studio/sketch-logic.ts")

SKETCH_HARNESS = r"""
const assert = require('assert');
const [p] = process.argv.slice(2);
const S = require(require('path').resolve(p));

const METRICS = [
  { key: 'f0', value: 182.4, unit: 'Hz' },
  { key: 'formant_dispersion', value: 1078, unit: 'Hz' },
  { key: 'f1_median', value: 612, unit: 'Hz' },
  { key: 'f2_median', value: 1748, unit: 'Hz' },
  { key: 'f3_median', value: 2700, unit: 'Hz' },
];
const TARGETS = { pitch: { low: 165, high: 255 }, resonance: { low: 1175, high: 1600 } };
function model(over) {
  return S.sketchPanelModel(Object.assign({
    result: { metrics: METRICS, targets: TARGETS },
    sessionId: 's1', klattwerk: true, resonanceUnit: 'dispersion_hz', sketches: {},
  }, over));
}
function rows(m) {
  return m.rows.map(function (r) { return [r.key, r.label, r.take, r.target]; });
}

// Full: both sides, measured against the target bands, in Hz.
var full = model({});
assert.strictEqual(full.available, true);
assert.deepStrictEqual(full.sides, ['take', 'target']);
assert.deepStrictEqual(full.requests, {
  take: { kind: 'take', session_id: 's1' }, target: { kind: 'target' },
});
assert.deepStrictEqual(rows(full), [
  ['f0', 'Pitch (F0)', '182 Hz', '165\u2013255 Hz'],
  ['resonance', 'Formant dispersion', '1078 Hz', '1175\u20131600 Hz'],
  ['f1', 'F1', '612 Hz', '—'],
  ['f2', 'F2', '1748 Hz', '—'],
  ['f3', 'F3', '2700 Hz', '—'],
]);

// Vocal tract length: 17500 / 1078 = 16.23 cm; the band's ends swap,
// 17500 / 1600 = 10.94 and 17500 / 1175 = 14.89.
assert.deepStrictEqual(rows(model({ resonanceUnit: 'vtl_cm' }))[1],
  ['resonance', 'Vocal tract length', '16.2 cm', '10.9\u201314.9 cm']);

// No synthesizer: the panel is absent.
var none = model({ klattwerk: false });
assert.strictEqual(none.available, false);
assert.deepStrictEqual(none.sides, []);

// No whole-recording formants: only the target can be sketched.
var noFormants = model({ result: { metrics: METRICS.slice(0, 2), targets: TARGETS } });
assert.deepStrictEqual(noFormants.sides, ['target']);
assert.strictEqual(noFormants.requests.take, undefined);
assert.deepStrictEqual(rows(noFormants)[2], ['f1', 'F1', '—', '—']);

// No target bands: only the take can be sketched.
var noTargets = model({ result: { metrics: METRICS, targets: {} } });
assert.deepStrictEqual(noTargets.sides, ['take']);
assert.deepStrictEqual(rows(noTargets).slice(0, 2), [
  ['f0', 'Pitch (F0)', '182 Hz', '—'],
  ['resonance', 'Formant dispersion', '1078 Hz', '—'],
]);

// Neither side: absent.
assert.strictEqual(
  model({ result: { metrics: [], targets: {} } }).available, false, 'nothing to sketch',
);
// A take that is not a saved session cannot be sketched.
assert.deepStrictEqual(model({ sessionId: null }).sides, ['target']);
// A side the server refused (null) is dropped.
assert.deepStrictEqual(model({ sketches: { take: null } }).sides, ['target']);

// Returned parameters fill the target formants and add tilt and open quotient.
var sketched = model({ sketches: {
  take: { f0_hz: 182.4, formants_hz: [612, 1748, 2700, 3700, 4900], tilt_db: 6, oq: 0.62 },
  target: {
    f0_hz: 204.8, formants_hz: [693.75, 2081.25, 3468.75, 4856.25, 6243.75], tilt_db: 0, oq: 0.6,
  },
} });
assert.deepStrictEqual(rows(sketched).slice(2), [
  ['f1', 'F1', '612 Hz', '694 Hz'],
  ['f2', 'F2', '1748 Hz', '2081 Hz'],
  ['f3', 'F3', '2700 Hz', '3469 Hz'],
  ['tilt', 'Spectral tilt', '6.0 dB', '0.0 dB'],
  ['oq', 'Open quotient', '0.62', '0.60'],
]);
var takeOnly = model({
  sketches: { take: { formants_hz: [612, 1748, 2700], tilt_db: 6, oq: 0.62 } },
});
assert.deepStrictEqual(rows(takeOnly).slice(5), [
  ['tilt', 'Spectral tilt', '6.0 dB', '—'],
  ['oq', 'Open quotient', '0.62', '—'],
]);

console.log('OK');
"""


@pytest.mark.requires_node
def test_sketch_panel_model(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(SKETCH_HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", "--import", "tsx", str(harness), str(SKETCH_LOGIC_TS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
