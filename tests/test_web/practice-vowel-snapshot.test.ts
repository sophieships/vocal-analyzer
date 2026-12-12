// Pure formatting and smoothing rules for connected-speech resonance_scale and personal vowel
// envelope snapshot tracking in Practice (web/app/practice/vowel-snapshot-logic.ts).
import assert from 'node:assert/strict';
import test from 'node:test';
import {
  formatCalibrationProgress,
  formatScaleReadout,
  formatVowelBaselineCaption,
  formatVowelShiftReadout,
  medianShift,
} from '../../web/app/practice/vowel-snapshot-logic';
import { createVowelSnapshotEngine } from '../../web/app/resonance-snapshot-engine';

test('formatScaleReadout formats brighter, darker and near-neutral connected speech', () => {
  assert.equal(
    formatScaleReadout({
      confidence: 'high',
      reasons: ['live_preview', 'trailing_window'],
      scale: 1.113,
      uncertainty_pct: 0.7,
      voiced_s: 5.2,
      template_variety: 32.0,
      margin: 0.61,
      fit_rms_db: 5.4,
    }),
    'Connected speech: +11.3% brighter (1.11×) (±0.7%)'
  );
  assert.equal(
    formatScaleReadout({
      confidence: 'moderate',
      reasons: ['live_preview', 'trailing_window'],
      scale: 0.945,
      uncertainty_pct: null,
      voiced_s: 3.4,
      template_variety: 12.1,
      margin: 0.4,
      fit_rms_db: 6.0,
    }),
    'Connected speech: −5.5% darker (0.94×)'
  );
  assert.equal(
    formatScaleReadout({
      confidence: 'moderate',
      reasons: ['live_preview', 'trailing_window'],
      scale: 1.002,
      uncertainty_pct: 1.0,
      voiced_s: 3.5,
      template_variety: 15.0,
      margin: 0.5,
      fit_rms_db: 5.8,
    }),
    'Connected speech: +0.2% near neutral (1.00×) (±1.0%)'
  );
});

test('an early estimate asks for more speech before showing a direction', () => {
  assert.equal(
    formatScaleReadout({
      confidence: 'low',
      reasons: ['live_preview', 'trailing_window', 'warming_up'],
      scale: 1.12,
      uncertainty_pct: 4.2,
      voiced_s: 1.9,
      template_variety: 12,
      margin: 0.5,
      fit_rms_db: 5,
    }),
    'Keep speaking. The resonance estimate is still settling.'
  );
});

test('formatScaleReadout explains every unavailable reason in plain words', () => {
  const unavailable = (
    reason:
      | 'too_little_sound_variety'
      | 'sample_rate_below_16khz'
      | 'competing_scale_minimum'
      | 'scale_out_of_range'
      | 'warming_up',
    voiced_s = 0
  ) =>
    formatScaleReadout({
      confidence: 'unavailable',
      reasons: [reason],
      scale: null,
      uncertainty_pct: null,
      voiced_s,
      template_variety: null,
      margin: null,
      fit_rms_db: null,
    });
  assert.equal(
    unavailable('too_little_sound_variety', 2.0),
    'Keep speaking varied words, or calibrate a vowel snapshot.'
  );
  assert.equal(
    unavailable('sample_rate_below_16khz'),
    'Connected-speech scale needs 16 kHz or higher audio.'
  );
  assert.equal(
    unavailable('competing_scale_minimum', 3.1),
    'Connected-speech reading uncertain — keep speaking naturally.'
  );
  assert.equal(unavailable('scale_out_of_range', 3.0), 'Connected-speech reading out of range.');
  assert.equal(unavailable('warming_up', 1.2), 'Connected speech warming up (1.2 s voiced)…');
  assert.equal(unavailable('warming_up', 0), 'Speak varied words for connected-speech resonance.');
});

test('formatVowelBaselineCaption notes pitch range, coverage and task changes', () => {
  const summary = {
    frame_count: 42,
    f0_min_hz: 132.4,
    f0_max_hz: 184.6,
    glide_semitones: 5.75,
    coverage_below_2500_hz: 0.89,
  };
  const ee = { vowel: 'ee', step: 2 };
  const oo = { vowel: 'oo', step: 2 };
  assert.equal(
    formatVowelBaselineCaption(summary, ee, ee),
    'Vowel baseline · ee, step 2 · 132–185 Hz (89% coverage)'
  );
  assert.equal(
    formatVowelBaselineCaption(summary, ee, oo),
    'Vowel baseline · ee, step 2 · 132–185 Hz (89% coverage) · Task changed — recalibrate for oo, step 2.'
  );
  assert.equal(
    formatCalibrationProgress(18),
    'Calibrating vowel — glide gently across pitch (18 voiced frames)…'
  );
});

test('medianShift and formatVowelShiftReadout smooth jitter and handle withholding', () => {
  assert.equal(medianShift([]), null);
  assert.equal(medianShift([9.1, 10.5, 9.8, 25.0, 9.4]), 9.8);
  assert.equal(medianShift([-4.0, -2.0]), -3.0);

  assert.equal(formatVowelShiftReadout(8.4, null), 'Vowel shift: +8.4% brighter than baseline');
  assert.equal(formatVowelShiftReadout(-4.1, null), 'Vowel shift: −4.1% darker than baseline');
  assert.equal(formatVowelShiftReadout(0.2, null), 'Vowel shift: +0.0% (matching baseline)');
  assert.equal(
    formatVowelShiftReadout(null, {
      shift_pct: null,
      fit_rms_db: null,
      supported_harmonics: 2,
      supported_low_harmonics: 1,
      confidence: 'unavailable',
      reason: 'insufficient_baseline_support',
    }),
    'Outside calibrated pitch/harmonic support — recalibrate with a wider glide.'
  );
  assert.equal(
    formatVowelShiftReadout(null, null),
    'Hold your vowel to read live brightness shift.'
  );
});

test('createVowelSnapshotEngine frees sessions on rate change and halts retries on load failure', async () => {
  let freed = 0;
  let loadCount = 0;
  const engine = createVowelSnapshotEngine(async () => {
    loadCount += 1;
    return {
      createSnapshotSession() {
        return {
          startCalibration() {},
          finishCalibration: () => '{}',
          clear() {},
          acceptSamples: () => JSON.stringify({ mode: 'idle', calibration_frames: 0, match: null }),
          free() {
            freed += 1;
          },
        };
      },
    };
  });
  const pcm = new Float32Array(160);
  engine.feedPcm(pcm, 48_000);
  await Promise.resolve();
  await Promise.resolve();
  assert.equal(loadCount, 1);
  assert.equal(freed, 0);
  engine.feedPcm(pcm, 44_100);
  await Promise.resolve();
  await Promise.resolve();
  assert.equal(freed, 1);

  let failLoads = 0;
  const failing = createVowelSnapshotEngine(async () => {
    failLoads += 1;
    throw new Error('CSP blocked wasm');
  });
  failing.feedPcm(pcm, 48_000);
  await Promise.resolve();
  await Promise.resolve();
  assert.equal(failing.isUnavailable(), true);
  failing.feedPcm(pcm, 48_000);
  failing.feedPcm(pcm, 48_000);
  assert.equal(failLoads, 1);
  assert.throws(() => failing.finishCalibration(), /wasm_unavailable/);
});
