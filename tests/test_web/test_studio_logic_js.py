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

// stripClassifications: pure — annotations gone, inputs untouched, other
// fields intact. Feeding the result to the consumers must produce exactly
// the coding-off render (that equivalence is what lets the per-surface
// toggle gate the whole surface in one place).
var annotated = [
  { key: 'f0', classification: 'feminine', value: 210 },
  { key: 'formant_dispersion', classification: 'androgynous', value: 1100 },
  { key: 'hnr_db', value: 18 },
  null,
];
var stripped = L.stripClassifications(annotated);
assert.strictEqual(L.genderCodingOn(stripped), false, 'stripped reads as coding off');
assert.strictEqual(L.verdictText(stripped), GENDER_OFF, 'stripped verdict is the off line');
assert.strictEqual(stripped[0].value, 210, 'other fields survive');
assert.strictEqual('classification' in stripped[0], false, 'annotation removed');
assert.strictEqual(stripped[2], annotated[2], 'untouched entries pass through by reference');
assert.strictEqual(annotated[0].classification, 'feminine', 'input not mutated');
assert.deepStrictEqual(L.stripClassifications(null), [], 'null input => empty');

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

// bandState: below / in / above with delta to the nearest band edge
assert.deepStrictEqual(L.bandState(126, { low: 145, high: 175 }), { state: 'below', delta: 19 });
assert.deepStrictEqual(L.bandState(160, { low: 145, high: 175 }), { state: 'in', delta: 0 });
assert.deepStrictEqual(L.bandState(190, { low: 145, high: 175 }), { state: 'above', delta: 15 });
assert.strictEqual(L.bandState(null, { low: 145, high: 175 }), null, 'no value -> null');
assert.strictEqual(L.bandState(126, null), null, 'no band -> null');
assert.strictEqual(L.bandState(126, { low: null, high: 175 }), null, 'half band -> null');

// verdictDetail: computed subline parts (text / mono / edit link)
function leads(pitchHz, dispHz) {
  return [
    { key: 'f0', value: pitchHz },
    { key: 'formant_dispersion', value: dispHz },
  ];
}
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
  assert.deepStrictEqual(L.cellStatus(metric, T), { caption: 'in your target band' });
  assert.strictEqual(L.verdictText([metric]), verdict);
});
function flat(parts) {
  return parts
    .map(function (p) { return p.edit ? '✎' : (p.mono != null ? p.mono : p.text); })
    .join('');
}

// pitch below band, resonance in band — the prototype's exact sentence shape
var d1 = L.verdictDetail(leads(126, 1300), T);
assert.strictEqual(
  flat(d1),
  'Median 126 Hz — 19 Hz below your 145\u2013175 Hz target band ✎.' +
  ' Resonance is tracking well; pitch height is the lever with the most headroom.'
);
assert.ok(d1.some(function (p) { return p.mono === '126 Hz'; }), 'value is a mono part');
assert.ok(d1.some(function (p) { return p.edit; }), 'edit pencil present');

// both in band
assert.strictEqual(
  flat(L.verdictDetail(leads(160, 1300), T)),
  'Median 160 Hz sits inside your 145\u2013175 Hz target band ✎.' +
  ' Resonance is tracking well too — both leads are in their target bands.'
);

// resonance off, pitch in — resonance leads
assert.strictEqual(
  flat(L.verdictDetail(leads(160, 1100), T)),
  'Formant dispersion 1100 Hz — 75 Hz below your 1175\u20131600 Hz target band ✎.' +
  ' Pitch is tracking well; resonance is the lever with the most headroom.'
);

// both off — pitch leads, resonance named as off too
assert.strictEqual(
  flat(L.verdictDetail(leads(190, 1100), T)),
  'Median 190 Hz — 15 Hz above your 145\u2013175 Hz target band ✎.' +
  ' Resonance is off band too — pitch is usually the stronger lever.'
);

// only pitch has a band
assert.strictEqual(
  flat(L.verdictDetail(leads(126, 1300), { pitch: T.pitch })),
  'Median 126 Hz — 19 Hz below your 145\u2013175 Hz target band ✎.' +
  ' Pitch height is the lever with the most headroom.'
);

// sub-half-Hz miss: never the self-contradictory "0 Hz below target"
assert.strictEqual(
  flat(L.verdictDetail(leads(144.7, 1300), T)),
  'Median 145 Hz — just below your 145\u2013175 Hz target band ✎.' +
  ' Resonance is tracking well; pitch height is the lever with the most headroom.'
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'f0', value: 144.7 }, T),
  { caption: 'just below target' }
);

// pitch-only band, in-band value: lead sentence stands alone (no closing)
assert.strictEqual(
  flat(L.verdictDetail(leads(160, 1300), { pitch: T.pitch })),
  'Median 160 Hz sits inside your 145\u2013175 Hz target band ✎.'
);

// no targets at all (tracking-only / legacy payloads) -> null (caller falls back)
assert.strictEqual(L.verdictDetail(leads(126, 1300), null), null);
assert.strictEqual(L.verdictDetail(leads(126, 1300), {}), null);
assert.strictEqual(L.verdictDetail([], T), null, 'no lead metrics -> null');

// Band-edge tolerances from the report (#674): a value within the tolerance
// of an edge, on either side, reads "at the edge"; outside it, in or out.
// Resonance carries no tolerance (held until #726), so it keeps in/out.
var TOL = { pitch: 2, expressiveness: 0.2 };
[144, 145, 146, 147, 173.5, 177].forEach(function (hz) {
  assert.strictEqual(L.bandState(hz, T.pitch, TOL.pitch).state, 'edge', String(hz));
});
assert.strictEqual(L.bandState(142.9, T.pitch, TOL.pitch).state, 'below');
assert.strictEqual(L.bandState(147.1, T.pitch, TOL.pitch).state, 'in');
assert.strictEqual(L.bandState(177.1, T.pitch, TOL.pitch).state, 'above');
assert.strictEqual(
  flat(L.verdictDetail(leads(144, 1300), T, TOL)),
  'Median 144 Hz is at the edge of your 145\u2013175 Hz target band ✎.' +
  ' Resonance is tracking well; pitch is too close to its band edge to say which side it is on.'
);
assert.strictEqual(
  flat(L.verdictDetail(leads(146, 1300), T, TOL)),
  'Median 146 Hz is at the edge of your 145\u2013175 Hz target band ✎.' +
  ' Resonance is tracking well; pitch is too close to its band edge to say which side it is on.',
  'either side of the edge gives the same advice'
);
assert.strictEqual(
  flat(L.verdictDetail(leads(142, 1300), T, TOL)),
  'Median 142 Hz — 3 Hz below your 145\u2013175 Hz target band ✎.' +
  ' Resonance is tracking well; pitch height is the lever with the most headroom.'
);
assert.strictEqual(
  flat(L.verdictDetail(leads(146, 1100), T, TOL)),
  'Formant dispersion 1100 Hz — 75 Hz below your 1175\u20131600 Hz target band ✎.' +
  ' Resonance is the lever with the most headroom.',
  'an off-band resonance leads over a pitch at its edge'
);
assert.strictEqual(
  flat(L.verdictDetail(leads(160, 1170), T, TOL)),
  'Formant dispersion 1170 Hz — 5 Hz below your 1175\u20131600 Hz target band ✎.' +
  ' Pitch is tracking well; resonance is the lever with the most headroom.',
  'no resonance tolerance: dispersion keeps in/out wording'
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'f0', value: 146 }, T, TOL),
  { caption: 'at the edge of your target band' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'f0', value: 150 }, T, TOL),
  { caption: 'in your target band' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'formant_dispersion', value: 1180 }, T, TOL),
  { caption: 'primary resonance metric · in your target band' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'pitch_expressiveness', value: 2.9 }, T, TOL),
  { caption: 'at the edge of your expressiveness target' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'pitch_expressiveness', value: 6.2 }, T, TOL),
  { caption: 'at the edge of your expressiveness target' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'pitch_expressiveness', value: 3.3 }, T, TOL),
  { caption: 'within your expressiveness target' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'pitch_expressiveness', value: 2.7 }, T, TOL),
  { caption: 'below your expressiveness target' }
);

// verdictParts: the OFF-band lead's phrase is emphasized; in-band stays plain
function classified(pHz, dHz) {
  return [
    { key: 'f0', value: pHz, classification: 'masculine' },
    { key: 'formant_dispersion', value: dHz, classification: 'androgynous' },
  ];
}
var vp = L.verdictParts(classified(126, 1300), T); // pitch off, resonance in
assert.deepStrictEqual(vp, [
  { text: 'Masculine-leaning pitch', emphasis: true },
  { text: ', ', emphasis: false },
  { text: 'androgynous resonance', emphasis: false },
  { text: '.', emphasis: false },
]);
assert.ok(
  L.verdictParts(classified(160, 1300), T).every(function (p) { return !p.emphasis; }),
  'all in band -> no emphasis'
);
assert.ok(
  L.verdictParts(classified(126, 1300), null).every(function (p) { return !p.emphasis; }),
  'no targets -> no emphasis'
);
assert.ok(
  L.verdictParts(classified(144, 1300), T, TOL).every(function (p) { return !p.emphasis; }),
  'a pitch at its band edge is not emphasized as off target'
);
assert.deepStrictEqual(
  L.verdictParts([], T),
  [{ text: 'Tracking your voice — gender coding is off.', emphasis: false }],
  'no classifications -> gender-off line'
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
  { caption: '19 Hz below target' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'f0', value: 160 }, T),
  { caption: 'in your target band' }
);
assert.strictEqual(L.cellStatus({ key: 'f0', value: 126 }, null), null, 'no target -> no caption');
assert.deepStrictEqual(
  L.cellStatus({ key: 'formant_dispersion', value: 1100 }, T),
  { caption: 'primary resonance metric · 75 Hz below target' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'formant_dispersion', value: 1100 }, null),
  { caption: 'primary resonance metric' },
  'dispersion keeps its role note without a target'
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'pitch_expressiveness', value: 4 }, T),
  { caption: 'within your expressiveness target' }
);
assert.deepStrictEqual(
  L.cellStatus({ key: 'pitch_expressiveness', value: 1.2 }, T),
  { caption: 'below your expressiveness target' }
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
  { caption: 'within your expressiveness target' },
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
