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

function metrics(pitchClass, resClass) {
  return [
    { key: 'f0', classification: pitchClass },
    { key: 'formant_dispersion', classification: resClass },
  ];
}

// verdictText branch matrix (gender-off + masc/andro/fem, both/one classified)
assert.strictEqual(
  L.verdictText(metrics('feminine', 'masculine'), false),
  'Tracking your voice — gender coding is off.'
);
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

// shortLabelOf: server short_label wins; fallback map for pre-tagging
// sessions; full label, then key, as last resorts
assert.strictEqual(L.shortLabelOf({ key: 'f0', short_label: 'Median F0' }), 'Median F0');
assert.strictEqual(L.shortLabelOf({ key: 'formant_dispersion' }), 'Formant dispersion');
assert.strictEqual(L.shortLabelOf({ key: 'mystery', label: 'Mystery Metric' }), 'Mystery Metric');
assert.strictEqual(L.shortLabelOf({ key: 'mystery' }), 'mystery');

// cellStatus: the caption under each cell, against the user's bands
var T = {
  pitch: { low: 145, high: 175 },
  resonance: { low: 1175, high: 1600 },
  expressiveness: { low: 3, high: 6 },
};
[
  [150, 'masculine', 'Masculine-leaning pitch.'],
  [170, 'feminine', 'Feminine-leaning pitch.'],
].forEach(function ([value, classification, verdict]) {
  var metric = { key: 'f0', value, classification };
  assert.deepStrictEqual(L.cellStatus(metric, T), { caption: 'inside your band' });
  assert.strictEqual(L.verdictText([metric]), verdict);
});
// sub-half-Hz miss: never the self-contradictory "0 Hz under your band"
assert.deepStrictEqual(
  L.cellStatus({ key: 'f0', value: 144.7 }, T),
  { caption: 'just under your band' }
);

// Band-edge tolerances from the report (#674): a value within the tolerance
// of an edge, on either side, reads "at the edge"; outside it, in or out.
// Resonance carries no tolerance (held until #726), so it keeps in/out.
var TOL = { pitch: 2, expressiveness: 0.2 };
[144, 145, 146, 147, 173.5, 177].forEach(function (hz) {
  assert.deepStrictEqual(
    L.cellStatus({ key: 'f0', value: hz }, T, TOL),
    { caption: 'at the edge of your band' },
    String(hz)
  );
});
assert.deepStrictEqual(
  L.cellStatus({ key: 'f0', value: 142.9 }, T, TOL),
  { caption: '2 Hz under your band' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'f0', value: 147.1 }, T, TOL),
  { caption: 'inside your band' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'f0', value: 177.1 }, T, TOL),
  { caption: '2 Hz over your band' }
);

assert.deepStrictEqual(
  L.cellStatus({ key: 'f0', value: 146 }, T, TOL),
  { caption: 'at the edge of your band' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'f0', value: 150 }, T, TOL),
  { caption: 'inside your band' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'formant_dispersion', value: 1180 }, T, TOL),
  { caption: 'primary resonance metric · inside your band' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'pitch_expressiveness', value: 2.9 }, T, TOL),
  { caption: 'at the edge of your band' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'pitch_expressiveness', value: 6.2 }, T, TOL),
  { caption: 'at the edge of your band' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'pitch_expressiveness', value: 3.3 }, T, TOL),
  { caption: 'inside your band' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'pitch_expressiveness', value: 2.7 }, T, TOL),
  { caption: '0.3 ST under your band' }
);

// measuredSummary: the "Everything measured" sentence. Families and vowel charts are words,
// measurements and the things not measured are numerals; empty parts are left out.
assert.strictEqual(
  L.measuredSummary({ measurements: 18, families: 4, vowelCharts: 2, unmeasured: 3 }),
  "18 measurements in four families, two vowel charts, and 3 things this recording couldn't give."
);
assert.strictEqual(
  L.measuredSummary({ measurements: 1, families: 1, vowelCharts: 1, unmeasured: 1 }),
  "1 measurement in one family, one vowel chart, and 1 thing this recording couldn't give."
);
assert.strictEqual(
  L.measuredSummary({ measurements: 5, families: 3, vowelCharts: 0, unmeasured: 2 }),
  "5 measurements in three families and 2 things this recording couldn't give."
);
assert.strictEqual(
  L.measuredSummary({ measurements: 5, families: 3, vowelCharts: 0, unmeasured: 0 }),
  '5 measurements in three families.'
);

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

// cellStatus: lead deltas, resolved expressiveness target, descriptive captions
assert.deepStrictEqual(
  L.cellStatus({ key: 'f0', value: 126 }, T),
  { caption: '19 Hz under your band' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'f0', value: 160 }, T),
  { caption: 'inside your band' }
);
assert.strictEqual(L.cellStatus({ key: 'f0', value: 126 }, null), null, 'no target -> no caption');
assert.deepStrictEqual(
  L.cellStatus({ key: 'formant_dispersion', value: 1100 }, T),
  { caption: 'primary resonance metric · 75 Hz under your band' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'formant_dispersion', value: 1100 }, null),
  { caption: 'primary resonance metric' },
  'dispersion keeps its role note without a target'
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'pitch_expressiveness', value: 4 }, T),
  { caption: 'inside your band' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'pitch_expressiveness', value: 1.2 }, T),
  { caption: '1.8 ST under your band' }
);
assert.strictEqual(
  L.cellStatus({ key: 'pitch_expressiveness', value: 4 }, { expressiveness: null }),
  null,
  'an explicit tracking-only target must not fabricate the legacy 3-6 ST band',
);
assert.deepStrictEqual(
  L.cellStatus(
    { key: 'pitch_expressiveness', value: 2.9 },
    { expressiveness: { low: 2.5, high: 5 } },
  ),
  { caption: 'inside your band' },
  'saved expressiveness override governs the Studio caption',
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'hnr_db', value: 14.1 }, T), { caption: 'voice clarity' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'percentage_voiced', value: 0.5 }, T), { caption: 'of frames' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'f1_median', value: 422 }, T),
  { caption: 'F1', tone: 'f1' }
);
assert.strictEqual(L.cellStatus({ key: 'unknown_metric', value: 1 }, T), null);

// cellMeter: percent positions on the full reference span; null without a band
var RANGES = {
  pitch: { masculine: { low: 90 }, feminine: { high: 255 } },
  formant_dispersion: { masculine: { low: 850 }, feminine: { high: 1650 } },
};
var meter = L.cellMeter({ key: 'f0', value: 126 }, T, RANGES);
assert.ok(Math.abs(meter.val - ((126 - 90) / 165) * 100) < 1e-9, 'value pct on the full span');
assert.ok(Math.abs(meter.bandLeft - ((145 - 90) / 165) * 100) < 1e-9, 'band low pct');
assert.ok(Math.abs(meter.bandRight - ((175 - 90) / 165) * 100) < 1e-9, 'band high pct');
assert.ok(L.cellMeter({ key: 'formant_dispersion', value: 1100 }, T, RANGES), 'dispersion meter');
var em = L.cellMeter({ key: 'pitch_expressiveness', value: 3 }, {}, {});
assert.strictEqual(em.val, 50, 'expressiveness meter on the fixed 0-6 ST span');
assert.strictEqual(
  L.cellMeter({ key: 'pitch_expressiveness', value: 3 }, { expressiveness: null }, {}),
  null,
  'tracking-only expressiveness has no meter band',
);
var customEm = L.cellMeter(
  { key: 'pitch_expressiveness', value: 4 },
  { expressiveness: { low: 2.5, high: 5 } },
  {},
);
assert.strictEqual(customEm.bandLeft, (2.5 / 6) * 100, 'custom expressiveness band low');
assert.strictEqual(customEm.bandRight, (5 / 6) * 100, 'custom expressiveness band high');
assert.strictEqual(L.cellMeter({ key: 'f0', value: 126 }, {}, RANGES), null, 'no target');
assert.strictEqual(L.cellMeter({ key: 'f0', value: null }, T, RANGES), null, 'no value');
assert.strictEqual(L.cellMeter({ key: 'hnr_db', value: 14 }, T, RANGES), null, 'no band');
var clamped = L.cellMeter({ key: 'f0', value: 9999 }, T, RANGES);
assert.strictEqual(clamped.val, 100, 'value clamps to the span');

// compactCell: compound values lay out as pieces with dim separators
assert.deepStrictEqual(
  L.compactCell({
    key: 'f0_distribution', value: 126.2,
    extras: { p5_hz: 106.4, p95_hz: 179.1, iqr_hz: 34.2 },
  }),
  {
    main: [
      { text: '106' }, { text: ' / ', dim: true },
      { text: '126' }, { text: ' / ', dim: true },
      { text: '179' },
    ],
    caption: 'p5 · median · p95 · IQR 34 Hz',
  }
);
assert.strictEqual(
  L.compactCell({ key: 'f0_distribution', value: 126, extras: {} }), null,
  'no structured extras -> ordinary cell (legacy payloads)'
);
assert.deepStrictEqual(
  L.compactCell({
    key: 'voice_quality_perception',
    extras: { severity: 100.04, uncertainty_mae: 11.52 },
  }),
  {
    main: [{ text: 'severity 100 / 100' }],
    caption: 'CAPE-V VAS (predicted) · not a gender score' +
      ' · typical held-out error (MAE) on PVQD: 11.5',
  }
);
assert.deepStrictEqual(
  L.compactCell({
    key: 'per_vowel_coverage',
    extras: { segment_count: 12, vowel_class_count: 5, mean_stability: 0.824 },
  }),
  {
    main: [{ text: '12' }, { text: ' / ', dim: true }, { text: '5' }],
    caption: 'segments / vowel classes · stability 0.82',
  }
);
assert.strictEqual(L.compactCell({ key: 'f0', value: 126 }), null, 'plain metrics stay plain');

// mergedJitterShimmer: one cell from two metrics, evidence rides on jitter's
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
assert.strictEqual(L.evidenceInfo(merged).cls, 'ev-descriptive');
assert.deepStrictEqual(L.compactCell(merged).main, [
  { text: '3.331%' }, { text: ' / ', dim: true }, { text: '9.884%' },
]);
assert.strictEqual(L.compactCell(merged).caption, 'descriptive');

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

// The legend names every dot with the dot's own label (one vocabulary).
var legendLabels = [];
L.evidenceLegend().forEach(function (entry) {
  entry.label.split(' / ').forEach(function (label) {
    legendLabels.push(entry.cls + ':' + label);
  });
});
['externally anchored', 'continuity-tested', 'descriptive only', 'experimental',
 'externally validated perception'].forEach(function (tier) {
  var info = L.evidenceInfo(withTier(tier));
  assert.ok(
    legendLabels.includes(info.cls + ':' + info.label), tier + ' dot label missing from legend',
  );
});
assert.strictEqual(L.evidenceInfo({ key: 'f0' }), null, 'no extras => null');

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

    from vocal_analyzer.summaries.metric_registry import _SHORT_LABELS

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
    assert js_map == dict(_SHORT_LABELS), (
        "studio-logic.ts FALLBACK_SHORT_LABEL drifted from metric_registry._SHORT_LABELS"
    )
