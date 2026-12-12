"""Node-driven unit tests for studio-logic.ts (the Studio's pure logic).

Covers the branch matrix the DOM golden can't reach with its single fixture:
the verdict phrasing across classifications + the gender-off fallback, the
key->family fallback for pre-tagging sessions, and the evidence-tier mapping.
A companion test (test_studio_fallback_matches_registry) drift-checks the
fallback family map against the Python registry. Skips without node.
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

// familyOf / isLead: server-supplied family wins; otherwise the fallback map
assert.strictEqual(L.familyOf({ key: 'f0', family: 'Pitch' }), 'Pitch');
assert.strictEqual(L.familyOf({ key: 'formant_dispersion' }), 'Resonance', 'fallback by key');
assert.strictEqual(L.familyOf({ key: 'hnr_db' }), 'Weight & quality', 'fallback by key');
assert.strictEqual(L.familyOf({ key: 'totally_unknown' }), 'Other', 'unknown => Other');
assert.strictEqual(L.isLead({ key: 'f0' }), true, 'f0 leads Pitch via fallback');
assert.strictEqual(L.isLead({ key: 'formant_dispersion' }), true, 'dispersion leads Resonance');
assert.strictEqual(L.isLead({ key: 'vtl_cm' }), false, 'vtl is not the resonance lead');
assert.strictEqual(L.isLead({ key: 'resonance_scale' }), false, 'resonance_scale is not the lead');
assert.strictEqual(L.familyOf({ key: 'resonance_scale' }), 'Resonance', 'resonance_scale family');
assert.strictEqual(
  L.isLead({ key: 'f0', is_family_default: true, family: 'Pitch' }), true, 'server default',
);

// shortLabelOf: server short_label wins; fallback map for pre-tagging
// sessions; full label, then key, as last resorts
assert.strictEqual(L.shortLabelOf({ key: 'f0', short_label: 'Median F0' }), 'Median F0');
assert.strictEqual(L.shortLabelOf({ key: 'formant_dispersion' }), 'Formant dispersion');
assert.strictEqual(L.shortLabelOf({ key: 'mystery', label: 'Mystery Metric' }), 'Mystery Metric');
assert.strictEqual(L.shortLabelOf({ key: 'mystery' }), 'mystery');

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

// compactCell: a compound value is one string with its unit, and a line naming its parts
assert.deepStrictEqual(
  L.compactCell({
    key: 'f0_distribution', value: 126.2,
    extras: { p5_hz: 106.4, p95_hz: 179.1, iqr_hz: 34.2 },
  }),
  { value: '106 / 126 / 179 Hz', detail: 'p5, median and p95; IQR 34 Hz' }
);
assert.strictEqual(
  L.compactCell({ key: 'f0_distribution', value: 126, extras: {} }), null,
  'no structured extras -> ordinary row (legacy payloads)'
);
assert.deepStrictEqual(
  L.compactCell({
    key: 'voice_quality_perception',
    extras: { severity: 100.04, uncertainty_mae: 11.52 },
  }),
  { value: 'severity 100 / 100', detail: null },
  'the rating has no caption; its explain sheet says what it is'
);
assert.deepStrictEqual(
  L.compactCell({
    key: 'per_vowel_coverage',
    extras: { segment_count: 12, vowel_class_count: 5, mean_stability: 0.824 },
  }),
  { value: '12 / 5', detail: 'Segments and vowel classes; stability 0.82' }
);
assert.strictEqual(L.compactCell({ key: 'f0', value: 126 }), null, 'plain metrics stay plain');

// mergedJitterShimmer: one row from two metrics, evidence rides on jitter's
var merged = L.mergedJitterShimmer(
  {
    key: 'jitter_local', value: 3.331, formatted_value: '3.331%', tooltip: 'jit',
    category: 'secondary', extras: { evidence_status: { tier: 'descriptive only' } },
  },
  { key: 'shimmer_local', value: 9.884, formatted_value: '9.884%', category: 'secondary' }
);
assert.strictEqual(merged.key, 'jitter_shimmer');
assert.strictEqual(merged.short_label, 'Jitter / Shimmer');
assert.strictEqual(merged.formatted_value, '3.331% / 9.884%');
assert.strictEqual(L.evidenceLabel(merged), 'Descriptive only');
assert.deepStrictEqual(L.compactCell(merged), { value: '3.331% / 9.884%', detail: null });

// evidenceLabel: each tier reads as the catalog names it; an unknown tier or none -> null
function withTier(tier) { return { extras: { evidence_status: { tier: tier } } }; }
assert.strictEqual(L.evidenceLabel(withTier('externally anchored')), 'Externally anchored');
assert.strictEqual(L.evidenceLabel(withTier('continuity-tested')), 'Continuity-tested');
assert.strictEqual(L.evidenceLabel(withTier('experimental')), 'Experimental');
assert.strictEqual(
  L.evidenceLabel(withTier('externally validated perception')), 'Externally validated perception',
);
assert.strictEqual(L.evidenceLabel(withTier('bogus-tier')), null);
assert.strictEqual(L.evidenceLabel(withTier('toString')), null, 'only the catalog\'s own tiers');
assert.strictEqual(L.evidenceLabel({ key: 'f0' }), null, 'no extras => null');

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


@pytest.mark.requires_node
def test_studio_fallback_matches_registry(tmp_path: Path) -> None:
    """The JS FALLBACK_FAMILY map must not drift from the Python registry."""
    import json

    from vocal_analyzer.summaries.metric_registry import _METRIC_FAMILIES

    dump = tmp_path / "dump.cjs"
    dump.write_text(
        f"const logic = require({str(STUDIO_LOGIC_JS.resolve())!r});"
        "process.stdout.write(JSON.stringify(logic.FALLBACK_FAMILY));",
        encoding="utf-8",
    )
    out = subprocess.run(
        ["node", "--import", "tsx", str(dump)], capture_output=True, text=True, timeout=60
    )
    assert out.returncode == 0, out.stderr
    js_map = json.loads(out.stdout)
    py_map = {key: family.value for key, family in _METRIC_FAMILIES.items()}
    assert js_map == py_map, (
        "studio-logic.ts FALLBACK_FAMILY drifted from metric_registry._METRIC_FAMILIES"
    )


@pytest.mark.requires_node
def test_studio_short_labels_match_registry(tmp_path: Path) -> None:
    """The JS FALLBACK_SHORT_LABEL map must not drift from the Python registry."""
    import json

    from vocal_analyzer.summaries.short_labels import SHORT_LABELS

    dump = tmp_path / "dump.cjs"
    dump.write_text(
        f"const logic = require({str(STUDIO_LOGIC_JS.resolve())!r});"
        "process.stdout.write(JSON.stringify(logic.FALLBACK_SHORT_LABEL));",
        encoding="utf-8",
    )
    out = subprocess.run(
        ["node", "--import", "tsx", str(dump)], capture_output=True, text=True, timeout=60
    )
    assert out.returncode == 0, out.stderr
    js_map = json.loads(out.stdout)
    assert js_map == dict(SHORT_LABELS), (
        "studio-logic.ts FALLBACK_SHORT_LABEL drifted from short_labels.SHORT_LABELS"
    )
