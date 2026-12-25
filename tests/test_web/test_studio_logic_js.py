"""Node-driven unit tests for studio-logic.ts (the Studio's pure logic).

Covers the branches the DOM golden can't reach with its single fixture. Skips without node.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

STUDIO_LOGIC_JS = Path("web/app/studio/studio-logic.ts")

HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const [p] = process.argv.slice(2);
global.window = undefined;
const L = require(require("path").resolve(p));

// confidenceConditions: the recording-quality warnings whose reason a low-confidence metric
// names, in the report's order; none for a metric that is not low confidence.
var warnings = [
  { key: 'warning_0', category: 'warning', formatted_value: 'Background noise is high.',
    extras: { reason: 'low_snr' } },
  { key: 'warning_1', category: 'warning', formatted_value: 'The recording clipped.',
    extras: { reason: 'clipping_detected' } },
  { key: 'warning_2', category: 'warning', formatted_value: 'Untagged note.', extras: {} },
];
assert.deepStrictEqual(
  L.confidenceConditions(
    { key: 'f0',
      extras: { confidence: 'low', confidence_reasons: ['clipping_detected', 'low_snr'] } },
    warnings
  ),
  ['Background noise is high.', 'The recording clipped.']
);
assert.deepStrictEqual(
  L.confidenceConditions({ key: 'f0', extras: { confidence_reasons: ['low_snr'] } }, warnings),
  []
);
assert.deepStrictEqual(
  L.confidenceConditions({ key: 'f0', extras: { confidence: 'low' } }, warnings),
  []
);

// The core grades a metric with three or more caveats 'unavailable' but keeps its value: that
// reading is no surer than a 'low' one. A metric without a value has no reading to doubt.
var doubtful = { key: 'formant_dispersion', value: 1129,
  extras: { confidence: 'unavailable',
    confidence_reasons: ['high_f0_burg_instability', 'low_snr', 'clipping_detected'] } };
assert.strictEqual(L.lowConfidence(doubtful), true, 'a value with three caveats is low confidence');
assert.deepStrictEqual(
  L.confidenceConditions(doubtful, warnings),
  ['Background noise is high.', 'The recording clipped.']
);
assert.strictEqual(L.lowConfidence({ ...doubtful, value: null }), false);
assert.strictEqual(L.lowConfidence({ ...doubtful, value: undefined }), false);
assert.strictEqual(L.lowConfidence({ value: 1129, extras: { confidence: 'low' } }), true);
assert.strictEqual(L.lowConfidence({ value: 1129, extras: { confidence: 'moderate' } }), false);
assert.strictEqual(L.lowConfidence({ value: 1129, extras: {} }), false);

// splitValueUnit: Hz rounds; other units peel off the formatted value
assert.deepStrictEqual(
  L.splitValueUnit({ value: 126.4, unit: 'Hz', formatted_value: '126.4 Hz' }),
  { value: '126', unit: 'Hz' }
);
assert.deepStrictEqual(
  L.splitValueUnit({ value: 2.94, unit: 'ST', formatted_value: '2.9 ST' }),
  { value: '2.9', unit: 'ST' }
);
assert.deepStrictEqual(
  L.splitValueUnit({ value: 0.176, unit: '', formatted_value: '0.176' }),
  { value: '0.176', unit: '' }
);
assert.deepStrictEqual(
  L.splitValueUnit({ value: null, unit: 'Hz', formatted_value: '' }),
  { value: '', unit: '' },
  'no value, empty formatted -> empty'
);
assert.strictEqual(L.splitValueUnit(null), null);
// compound Hz strings (distribution / range) must NOT collapse to the bare value
assert.deepStrictEqual(
  L.splitValueUnit({ value: 126, unit: 'Hz', formatted_value: '106 / 126 / 179 Hz (IQR 34 Hz)' }),
  { value: '106 / 126 / 179 Hz (IQR 34 Hz)', unit: '' }
);
assert.deepStrictEqual(
  L.splitValueUnit({ value: 235, unit: 'Hz', formatted_value: '85-320 Hz' }),
  { value: '85-320', unit: 'Hz' }
);

// rowValue: the rating out of 100, a value with its unit, a dash for no value
assert.strictEqual(
  L.rowValue({
    key: 'voice_quality_perception',
    extras: { severity: 100.04, uncertainty_mae: 11.52 },
  }),
  'severity 100 / 100'
);
assert.strictEqual(
  L.rowValue({ key: 'hnr_db', value: 18.4, unit: 'dB', formatted_value: '18.4 dB' }),
  '18.4 dB'
);
assert.strictEqual(
  L.rowValue({ key: 'hnr_db', value: null, unit: 'dB', formatted_value: '' }),
  '—'
);

console.log('OK');
"""


@pytest.mark.requires_node
def test_studio_logic(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", "--import", "tsx", str(harness), str(STUDIO_LOGIC_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
