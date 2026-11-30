import assert from 'node:assert/strict';
import test from 'node:test';
import { ApplicationError, validate, validateSettings } from '../../web/app/application/contracts';
import { report } from './analysis-report-fixture';

test('a report records the formant ceiling and preprocessing, and a report from before still reads; the ceiling is at most 8 kHz', () => {
  const recorded = { formant_mode: 'whole', max_formant_hz: 5000, preprocess: false } as const;
  assert.deepEqual(
    validate('AnalysisReport', { ...report, analysis_settings: recorded }).analysis_settings,
    recorded
  );
  const before = { formant_mode: 'whole', pitch_floor: 75 } as const;
  assert.deepEqual(
    validate('AnalysisReport', { ...report, analysis_settings: before }).analysis_settings,
    before
  );
  assert.deepEqual(validateSettings({ max_formant_hz: 8000 }), { max_formant_hz: 8000 });
  assert.throws(() => validateSettings({ max_formant_hz: 8000.5 }), ApplicationError);
  assert.throws(() => validateSettings({ max_formant_hz: 1e9 }), ApplicationError);
  assert.throws(() => validateSettings({ max_formant_hz: 0 }), ApplicationError);
  assert.throws(
    () => validateSettings({ max_formant_hz: Number.POSITIVE_INFINITY }),
    ApplicationError
  );
  assert.throws(() => validateSettings({ max_formant_hz: Number.NaN }), ApplicationError);
  assert.throws(() => validateSettings({ preprocess: 'no' }), ApplicationError);
});
