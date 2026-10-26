"""Node-driven unit tests for settings-logic.ts (the Settings surface math).

Covers band validation/clamping, the dispersion<->VTL conversion, and the
target_overrides diff — without a DOM. Skips without node.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

SETTINGS_LOGIC_JS = Path("web/app/settings-logic.ts")

HARNESS = r"""
const assert = require('assert');
const [p] = process.argv.slice(2);
global.window = undefined;
const L = require(require("path").resolve(p));

// validateBand
assert.deepStrictEqual(L.validateBand(145, 175), { ok: true, error: null });
assert.strictEqual(L.validateBand(175, 175).ok, false, 'low == high is invalid');
assert.strictEqual(L.validateBand(180, 175).ok, false, 'low > high is invalid');
assert.strictEqual(L.validateBand(NaN, 175).ok, false, 'NaN is invalid');
assert.strictEqual(L.validateBand(null, 175).ok, false, 'null is invalid');

// narrowBandNote: a valid band under one semitone gets a note; saving stays allowed.
// 12 * log2(165 / 160) = 0.53 ST; 12 * log2(165 / 155) = 1.08 ST.
assert.strictEqual(L.narrowBandNote('pitch', 160, 165),
  'This band is narrower than one semitone, so most takes will read near or outside it.' +
  ' You can still save it.');
assert.strictEqual(L.narrowBandNote('pitch', 155, 165), null, 'androgynous default is not narrow');
assert.notStrictEqual(L.narrowBandNote('expressiveness', 3, 3.8), null, '0.8 ST is narrow');
assert.strictEqual(L.narrowBandNote('expressiveness', 3, 4), null, 'exactly 1 ST is not narrow');
assert.strictEqual(L.narrowBandNote('pitch', 170, 165), null, 'invalid band: error instead');
assert.strictEqual(L.narrowBandNote('pitch', NaN, 165), null);

// pitchRangeError: the analysis pitch range uses the server's limits and order.
assert.strictEqual(L.pitchRangeError(75, 600), null);
assert.strictEqual(L.pitchRangeError(30, 600), 'The pitch floor must be at least 40 Hz.');
assert.strictEqual(L.pitchRangeError(75, 1500), 'The pitch ceiling must be at most 1200 Hz.');
assert.strictEqual(L.pitchRangeError(300, 250), 'The pitch ceiling must be above the floor.');
assert.strictEqual(L.pitchRangeError(300, 300), 'The pitch ceiling must be above the floor.');
assert.strictEqual(L.pitchRangeError(NaN, 600), 'Enter a pitch floor and a pitch ceiling.');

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

// resonanceUnitLabel: canonical dispersion Hz vs derived VTL cm.
assert.strictEqual(L.resonanceUnitLabel('dispersion_hz'), 'Hz');
assert.strictEqual(L.resonanceUnitLabel('vtl_cm'), 'cm');
assert.strictEqual(L.resonanceUnitLabel(undefined), 'Hz', 'unknown -> Hz default');

// resonanceReading: Hz stays the source of truth (int digits); vtl_cm is a
// derived display transform (17500/hz, one decimal), never a 0-100 score.
assert.deepStrictEqual(
  L.resonanceReading(1250, 'dispersion_hz'), { value: 1250, unit: 'Hz', digits: 0 }
);
assert.deepStrictEqual(
  L.resonanceReading(1250, 'vtl_cm'), { value: 14, unit: 'cm', digits: 1 }
);
assert.deepStrictEqual(
  L.resonanceReading(null, 'dispersion_hz'), { value: null, unit: 'Hz', digits: 0 }
);
assert.deepStrictEqual(
  L.resonanceReading(0, 'vtl_cm'), { value: null, unit: 'cm', digits: 1 },
  'non-positive dispersion -> null cm value'
);

// resonanceBand: Hz passes through; vtl_cm SWAPS endpoints (the axis inverts,
// so a higher dispersion is a shorter tract) to keep low <= high in display.
assert.deepStrictEqual(
  L.resonanceBand({ low: 1000, high: 1400 }, 'dispersion_hz'),
  { low: 1000, high: 1400 }
);
assert.deepStrictEqual(
  L.resonanceBand({ low: 1250, high: 1750 }, 'vtl_cm'),
  { low: 10, high: 14 },
  'cm band: 17500/1750=10 (low) .. 17500/1250=14 (high) — swapped'
);
assert.strictEqual(
  L.resonanceBand({ low: 1000, high: null }, 'vtl_cm'), null, 'incomplete band -> null'
);
assert.strictEqual(L.resonanceBand(null, 'vtl_cm'), null, 'no band -> null');
// vtlBandHint: the Settings help line, one decimal. 17500/1300 = 13.4615 ->
// 13.46 -> "13.5"; 17500/1175 = 14.8936 -> 14.89 -> "14.9".
assert.strictEqual(
  L.vtlBandHint({ low: 1175, high: 1300 }), '≈ 13.5\u201314.9 cm vocal tract', 'feminine band hint'
);
assert.strictEqual(L.vtlBandHint({ low: 0, high: 1300 }), null, 'unconvertible band -> no hint');
// Honesty: a band whose endpoint passes the isNum check but can't convert (a
// non-positive dispersion -> vtlCm null) is rejected WHOLE, never rendered as a
// half-null "12.5/null" cm band. Both a zero and a negative low are covered.
assert.strictEqual(
  L.resonanceBand({ low: 0, high: 1400 }, 'vtl_cm'), null,
  'zero low: vtlCm(0)=null -> reject the whole cm band, not {low:12.5, high:null}'
);
assert.strictEqual(
  L.resonanceBand({ low: -5, high: 1400 }, 'vtl_cm'), null,
  'negative low: vtlCm(-5)=null -> reject the whole cm band'
);
// The SAME degenerate band in Hz passes through untouched — no conversion runs,
// so there is nothing to reject (the Hz axis is not inverted).
assert.deepStrictEqual(
  L.resonanceBand({ low: 0, high: 1400 }, 'dispersion_hz'), { low: 0, high: 1400 },
  'Hz unit does not convert, so a zero-low band is not rejected'
);

// bandsEqual
assert.strictEqual(L.bandsEqual({ low: 1, high: 2 }, { low: 1, high: 2 }), true);
assert.strictEqual(L.bandsEqual({ low: 1, high: 2 }, { low: 1, high: 3 }), false);
assert.strictEqual(L.bandsEqual(null, null), true);

// diffOverrides: default-matching clears (null), edited sets, untargeted skipped
const defaults = {
  pitch: { low: 165, high: 255 },
  resonance: { low: 1175, high: 1300 },
  expressiveness: { low: 3, high: 6 },
};
const edited = {
  pitch: { low: 170, high: 260 },
  resonance: { low: 1175, high: 1300 },
  expressiveness: { low: 2.5, high: 5 },
};
const patch = L.diffOverrides(defaults, edited);
assert.deepStrictEqual(patch.pitch, { low: 170, high: 260 }, 'edited pitch is set');
assert.strictEqual(patch.resonance, null, 'unchanged resonance clears its override');
assert.deepStrictEqual(
  patch.expressiveness,
  { low: 2.5, high: 5 },
  'edited expressiveness is set',
);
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

// diffOverrides keeps a saved pitch anchor with an edited band and drops its step context
const saved = {
  pitch: { low: 200, high: 260, anchor: 185.3, step_context: '{"initial_anchor_hz":180}' },
};
assert.deepStrictEqual(
  L.diffOverrides(defaults, { pitch: { low: 170, high: 260 } }, saved),
  { pitch: { low: 170, high: 260, anchor: 185.3 } },
  'band edit keeps the anchor'
);
assert.deepStrictEqual(
  L.diffOverrides(defaults, { pitch: { low: 165, high: 255 } }, saved),
  { pitch: { anchor: 185.3 } },
  'returning to the profile band keeps the anchor'
);

// expressiveness domain: ST clamp guard + one-decimal-friendly step
assert.deepStrictEqual(L.clampBand('expressiveness', 0.1, 20), { low: 0.5, high: 12 });
assert.deepStrictEqual(L.clampBand('expressiveness', 2.5, 5), { low: 2.5, high: 5 });
assert.strictEqual(L.DOMAINS.expressiveness.unit, 'ST');

// backendAvailability: gate whisper-backend options on the /config capabilities.
const capsBoth = { transcription: { faster_whisper: true, mlx: true } };
const capsNoMlx = { transcription: { faster_whisper: true, mlx: false } };
const capsNone = { transcription: { faster_whisper: false, mlx: false } };
const MISSING = L.BACKEND_MISSING_ANNOTATION;
assert.strictEqual(MISSING, 'not installed');

// a specific backend is available iff its capability key is true
assert.deepStrictEqual(
  L.backendAvailability(capsBoth, 'mlx'), { available: true, annotation: null }
);
assert.deepStrictEqual(
  L.backendAvailability(capsNoMlx, 'mlx'), { available: false, annotation: MISSING }
);
// hyphenated option value maps to the underscore capability key
assert.strictEqual(L.backendAvailability(capsNoMlx, 'faster-whisper').available, true,
  'faster-whisper option maps to faster_whisper key');
assert.deepStrictEqual(
  L.backendAvailability(capsNone, 'faster-whisper'), { available: false, annotation: MISSING }
);
// auto = at least one transcription backend installed
assert.strictEqual(L.backendAvailability(capsBoth, 'auto').available, true);
assert.strictEqual(L.backendAvailability(capsNoMlx, 'auto').available, true,
  'auto stays available when only faster-whisper is installed');
assert.deepStrictEqual(
  L.backendAvailability(capsNone, 'auto'), { available: false, annotation: MISSING },
  'auto is unavailable only when neither backend is installed'
);
// absent/old-server capabilities -> everything available (never brick the selector)
assert.deepStrictEqual(L.backendAvailability(null, 'mlx'), { available: true, annotation: null });
assert.deepStrictEqual(
  L.backendAvailability(undefined, 'faster-whisper'), { available: true, annotation: null }
);
assert.deepStrictEqual(L.backendAvailability({}, 'mlx'), { available: true, annotation: null },
  'no transcription sub-object -> treated as available');
assert.deepStrictEqual(
  L.backendAvailability({ transcription: null }, 'mlx'), { available: true, annotation: null }
);
// a backend the report does not describe stays available (don't disable the unknown)
assert.strictEqual(L.backendAvailability(capsBoth, 'whisper-cpp').available, true,
  'an unreported backend is not disabled');

// partial report: auto inherits the per-key fail-open rule, so an unreported
// backend keeps auto available too — otherwise auto would claim "nothing
// installed" while the unreported backend's own option sits enabled below it.
const capsPartial = { transcription: { mlx: false } }; // faster_whisper unreported
assert.strictEqual(L.backendAvailability(capsPartial, 'auto').available, true,
  'auto stays available when a backend is unreported (fail open, consistent)');
assert.strictEqual(L.backendAvailability(capsPartial, 'faster-whisper').available, true,
  'the unreported backend itself stays enabled');
assert.deepStrictEqual(
  L.backendAvailability(capsPartial, 'mlx'), { available: false, annotation: MISSING },
  'the explicitly-false backend is still disabled'
);
assert.strictEqual(L.backendAvailability({ transcription: {} }, 'auto').available, true,
  'an empty transcription report disables nothing');

// malformed (wrong-typed) reports: all-available — including arrays, which are
// typeof "object" and previously slipped past the shape guard with
// inconsistent per-backend answers.
[false, 0, 'yes', 42, []].forEach((bad) => {
  assert.deepStrictEqual(
    L.backendAvailability(bad, 'mlx'), { available: true, annotation: null },
    'capabilities of type ' + Object.prototype.toString.call(bad) + ' -> available'
  );
});
[false, 'yes', 42, [], ['faster_whisper']].forEach((bad) => {
  ['auto', 'mlx', 'faster-whisper'].forEach((backend) => {
    assert.deepStrictEqual(
      L.backendAvailability({ transcription: bad }, backend),
      { available: true, annotation: null },
      'transcription of type ' + Object.prototype.toString.call(bad)
        + ' -> ' + backend + ' available'
    );
  });
});

// capabilitiesMalformed: present-but-wrong-shape is malformed; absent is not.
assert.strictEqual(L.capabilitiesMalformed(null), false, 'absent is a legit old server');
assert.strictEqual(L.capabilitiesMalformed(undefined), false);
assert.strictEqual(L.capabilitiesMalformed(capsBoth), false, 'well-formed is not malformed');
assert.strictEqual(L.capabilitiesMalformed({}), false,
  'missing transcription sub-object is tolerated');
assert.strictEqual(L.capabilitiesMalformed({ transcription: null }), false);
assert.strictEqual(L.capabilitiesMalformed(false), true, 'present false is a schema bug');
assert.strictEqual(L.capabilitiesMalformed([]), true, 'array capabilities is a schema bug');
assert.strictEqual(L.capabilitiesMalformed('yes'), true);
assert.strictEqual(L.capabilitiesMalformed({ transcription: [] }), true,
  'array transcription is a schema bug');
assert.strictEqual(L.capabilitiesMalformed({ transcription: 'yes' }), true);

console.log('OK');
"""


@pytest.mark.requires_node
def test_settings_logic(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", "--import", "tsx", str(harness), str(SETTINGS_LOGIC_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
