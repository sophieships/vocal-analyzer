"""Node-driven unit tests for studio-logic.js (the Studio's pure logic).

Covers the branch matrix the DOM golden can't reach with its single fixture:
the verdict phrasing across classifications + the gender-off fallback, the
key->family fallback for pre-tagging sessions, and the evidence-tier mapping.
A companion test (test_studio_fallback_matches_registry) drift-checks the
fallback family map against the Python registry. Skips without node.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

STUDIO_LOGIC_JS = Path("src/vocal_analyzer/web/static/studio-logic.js")

HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const [p] = process.argv.slice(2);
global.window = undefined;
vm.runInThisContext(fs.readFileSync(p, 'utf8'), { filename: p });
const L = globalThis.vaStudioLogic;

function metrics(pitchClass, resClass) {
  return [
    { key: 'f0', classification: pitchClass },
    { key: 'formant_dispersion', classification: resClass },
  ];
}

// verdictText branch matrix (gender-off + masc/andro/fem, both/one classified)
var GENDER_OFF = 'Tracking your voice — gender coding is off.';
[
  [['feminine', 'feminine'], 'Feminine-leaning pitch, feminine-leaning resonance.'],
  [['masculine', 'androgynous'], 'Masculine-leaning pitch, androgynous resonance.'],
  [['androgynous', 'masculine'], 'Androgynous pitch, masculine-leaning resonance.'],
  [['feminine', ''], 'Feminine-leaning pitch.'],
  [['', 'masculine'], 'Masculine-leaning resonance.'],
  [['', ''], GENDER_OFF],
].forEach(function (c) {
  assert.strictEqual(L.verdictText(metrics(c[0][0], c[0][1])), c[1], JSON.stringify(c[0]));
});
assert.strictEqual(L.verdictText([]), GENDER_OFF, 'no metrics => gender off');

assert.strictEqual(L.genderCodingOn(metrics('feminine', '')), true, 'one class => on');
assert.strictEqual(L.genderCodingOn(metrics('', '')), false, 'no class => off');

// familyOf / isLead: server-supplied family wins; otherwise the fallback map
assert.strictEqual(L.familyOf({ key: 'f0', family: 'Pitch' }), 'Pitch');
assert.strictEqual(L.familyOf({ key: 'formant_dispersion' }), 'Resonance', 'fallback by key');
assert.strictEqual(L.familyOf({ key: 'hnr_db' }), 'Weight & quality', 'fallback by key');
assert.strictEqual(L.familyOf({ key: 'totally_unknown' }), 'Other', 'unknown => Other');
assert.strictEqual(L.isLead({ key: 'f0' }), true, 'f0 leads Pitch via fallback');
assert.strictEqual(L.isLead({ key: 'formant_dispersion' }), true, 'dispersion leads Resonance');
assert.strictEqual(L.isLead({ key: 'vtl_cm' }), false, 'vtl is not the resonance lead');
assert.strictEqual(
  L.isLead({ key: 'f0', is_family_default: true, family: 'Pitch' }), true, 'server default',
);

// evidenceInfo: each tier maps to a dot class; unknown tier -> null
function withTier(tier) { return { extras: { evidence_status: { tier: tier } } }; }
assert.strictEqual(L.evidenceInfo(withTier('externally anchored')).cls, 'ev-anchored');
assert.strictEqual(L.evidenceInfo(withTier('continuity-tested')).cls, 'ev-continuity');
assert.strictEqual(L.evidenceInfo(withTier('descriptive only')).cls, 'ev-descriptive');
assert.strictEqual(L.evidenceInfo(withTier('experimental')).cls, 'ev-perception');
assert.strictEqual(
  L.evidenceInfo(withTier('externally validated perception')).cls, 'ev-perception',
);
assert.strictEqual(L.evidenceInfo(withTier('bogus-tier')), null);
assert.strictEqual(L.evidenceInfo({ key: 'f0' }), null, 'no extras => null');

console.log('OK');
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend JS tests")
def test_studio_logic(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", str(harness), str(STUDIO_LOGIC_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend JS tests")
def test_studio_fallback_matches_registry(tmp_path: Path) -> None:
    """The JS FALLBACK_FAMILY map must not drift from the Python registry."""
    import json

    from vocal_analyzer.summaries.metric_registry import _METRIC_FAMILIES

    dump = tmp_path / "dump.cjs"
    dump.write_text(
        "const fs=require('fs');const vm=require('vm');global.window=undefined;"
        f"vm.runInThisContext(fs.readFileSync({str(STUDIO_LOGIC_JS)!r},'utf8'));"
        "process.stdout.write(JSON.stringify(globalThis.vaStudioLogic.FALLBACK_FAMILY));",
        encoding="utf-8",
    )
    out = subprocess.run(["node", str(dump)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    js_map = json.loads(out.stdout)
    py_map = {key: family.value for key, family in _METRIC_FAMILIES.items()}
    assert js_map == py_map, (
        "studio-logic.js FALLBACK_FAMILY drifted from metric_registry._METRIC_FAMILIES"
    )
