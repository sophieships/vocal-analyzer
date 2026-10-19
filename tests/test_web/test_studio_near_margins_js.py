"""Node-driven checks of Studio's captions and verdict against near margins (#905).

studio-logic.ts reads the served near margins through bandStatus: a reading within
the margin of a goal band reads near, and only a lead beyond it is emphasized.
Skips without node.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

STUDIO_LOGIC_TS = Path("web/app/studio/studio-logic.ts")

NEAR_MARGIN_HARNESS = r"""
const assert = require('assert');
const [p] = process.argv.slice(2);
const L = require(require('path').resolve(p));

var T = {
  pitch: { low: 145, high: 175 },
  resonance: { low: 1175, high: 1600 },
  expressiveness: { low: 3, high: 6 },
};
var TOL = { pitch: 2, expressiveness: 0.2 };
function leads(pitchHz, dispHz) {
  return [
    { key: 'f0', value: pitchHz },
    { key: 'formant_dispersion', value: dispHz },
  ];
}
function classified(pHz, dHz) {
  return [
    { key: 'f0', value: pHz, classification: 'masculine' },
    { key: 'formant_dispersion', value: dHz, classification: 'androgynous' },
  ];
}
function flat(parts) {
  return parts
    .map(function (p) { return p.edit ? '✎' : (p.mono != null ? p.mono : p.text); })
    .join('');
}

// Near margins (#905): within 1 ST of the pitch band reads near. 145 / 2^(1/12)
// = 136.86 Hz, so 142 and 137 Hz are near and 136 Hz is outside.
var NM = { pitch: 1, resonance: 0.5, expressiveness: 0.5 };
assert.deepStrictEqual(
  L.cellStatus({ key: 'f0', value: 142 }, T, TOL, NM),
  { caption: 'near your band, 3 Hz under' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'f0', value: 137 }, T, TOL, NM),
  { caption: 'near your band, 8 Hz under' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'f0', value: 136 }, T, TOL, NM),
  { caption: '9 Hz under your band' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'f0', value: 136, extras: { confidence: 'low' } }, T, TOL, NM),
  { caption: 'about 9 Hz under your band' }
);
// 1175 / 2^(1/24) = 1141.55 Hz.
assert.deepStrictEqual(
  L.cellStatus({ key: 'formant_dispersion', value: 1150 }, T, TOL, NM),
  { caption: 'primary resonance metric · near your band, 25 Hz under' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'pitch_expressiveness', value: 2.5 }, T, TOL, NM),
  { caption: 'near your band, 0.5 ST under' }
);
assert.strictEqual(
  flat(L.verdictDetail(leads(142, 1300), T, TOL, NM)),
  'Median 142 Hz is near your 145\u2013175 Hz target band, 3 Hz under ✎.' +
  ' Resonance is tracking well; pitch height is the lever with the most headroom.'
);
assert.ok(
  L.verdictParts(classified(142, 1300), T, TOL, NM).every(function (p) { return !p.emphasis; }),
  'a near lead is not emphasized'
);
assert.strictEqual(
  L.verdictParts(classified(136, 1300), T, TOL, NM)[0].emphasis,
  true,
  'beyond the margin is emphasized'
);

console.log('OK');
"""


@pytest.mark.requires_node
def test_studio_near_margin_captions_and_verdict(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(NEAR_MARGIN_HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", "--import", "tsx", str(harness), str(STUDIO_LOGIC_TS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
