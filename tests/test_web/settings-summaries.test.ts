// The Summary row sentences in web/app/settings-summaries.ts, written out by hand.
import assert from 'node:assert/strict';
import test from 'node:test';
import * as S from '../../web/app/settings-summaries';

const FRESH = {
  pitch_floor: 75,
  pitch_ceiling: 600,
  formant_mode: 'both',
  sibilant_method: 'energy',
} as const;
const LABELS = { formant_mode: 'Whole recording', sibilant_method: 'Off' };

test('display names the resonance unit', () => {
  assert.equal(S.displaySummary('dispersion_hz'), 'Resonance in Hz.');
  assert.equal(S.displaySummary('vtl_cm'), 'Resonance in cm.');
});

test('analysis defaults read as standard until one differs, then name each that does', () => {
  assert.equal(
    S.analysisSummary({ ...FRESH }, FRESH, (key) => LABELS[key]),
    'Standard for new recordings.'
  );
  assert.equal(
    S.analysisSummary(
      { ...FRESH, pitch_ceiling: 450, sibilant_method: 'off' },
      FRESH,
      (key) => LABELS[key]
    ),
    'Pitch range 75–450 Hz. Sibilant analysis Off.'
  );
  assert.equal(
    S.analysisSummary({ ...FRESH, formant_mode: 'whole' }, FRESH, (key) => LABELS[key]),
    'Formant mode Whole recording.'
  );
});

test('storage names the space used, the protection and stray files', () => {
  assert.equal(S.storageSummary(null, 0), 'Checking storage use…');
  assert.equal(
    S.storageSummary({ usage: 204e6, persistence: 'best-effort' }, 0),
    '204 MB used. Not persistent yet.'
  );
  assert.equal(
    S.storageSummary({ usage: 1.5e9, persistence: 'persistent' }, 1),
    '1.5 GB used. Persistent. 1 stored file without an entry.'
  );
  assert.equal(
    S.storageSummary({ usage: null, persistence: 'unavailable' }, 0),
    'This browser cannot keep storage persistent.'
  );
  assert.equal(
    S.storageSummary({ usage: 5e6, persistence: 'denied' }, 0),
    '5.0 MB used. Not persistent, so export a backup regularly.'
  );
});

test('the runtime says whether it is downloaded, and that a download waits while offline', () => {
  assert.equal(S.runtimeSummary(undefined, true), 'Checking the downloads…');
  assert.equal(S.runtimeSummary(25.3e6, false), 'Downloaded, 25 MB on this device.');
  assert.equal(
    S.runtimeSummary(null, true),
    'Not downloaded yet; it downloads the first time you analyze.'
  );
  assert.equal(
    S.runtimeSummary(null, false),
    'Not downloaded yet; it downloads the first time you analyze. Downloads wait for a connection.'
  );
  assert.equal(
    S.runtimeSummary('damaged', true),
    'Damaged; it downloads again the next time you analyze.'
  );
});

test('remote access says whether a key is saved here and whether the server asks for one', () => {
  assert.equal(S.remoteSummary(false, false), 'This server needs no key.');
  assert.equal(
    S.remoteSummary(true, false),
    'This server needs no key; one is saved on this device.'
  );
  assert.equal(
    S.remoteSummary(false, true),
    'This server needs a key; none is saved on this device.'
  );
  assert.equal(S.remoteSummary(true, true), 'Access key saved on this device.');
  assert.equal(S.remoteSummary(false, null), 'No access key on this device.');
});

test('layout says whether Practice keeps its own order', () => {
  assert.equal(S.layoutSummary(undefined), 'Practice shows the standard gauges.');
  assert.equal(S.layoutSummary({ practice: [] }), 'Practice shows the standard gauges.');
  assert.equal(S.layoutSummary({ practice: [{}] }), 'Practice shows your own choice of gauges.');
});
