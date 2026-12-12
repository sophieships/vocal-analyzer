// The words of the headline and the deltas (metric-words.ts), on the demo profile:
// 165-255 Hz, 1175-1300 Hz and 3.0-6.0 ST.
import assert from 'node:assert/strict';
import test from 'node:test';
import { deltaWords, headline, type MetricRead } from '../../web/app/metric-words';

const PITCH = { low: 165, high: 255 };
const RESONANCE = { low: 1175, high: 1300 };
const EXPRESSIVENESS = { low: 3, high: 6 };

function read(
  metric: MetricRead['metric'],
  value: number | null,
  prior: number | null,
  band: MetricRead['band'],
  status: MetricRead['status'],
  unit = metric === 'expressiveness' ? 'ST' : 'Hz'
): MetricRead {
  return { metric, value, prior, band, status, unit };
}
const inside = { state: 'in', side: null, distance: 0 } as const;
const under = (distance: number) => ({ state: 'out', side: 'under', distance }) as const;
const near = (distance: number, side: 'under' | 'over') =>
  ({ state: 'near', side, distance }) as const;

test('single-sentence pitch reads steady below the noise floor and toward above it', () => {
  const band = { low: 200, high: 270 };
  assert.deepEqual(deltaWords(read('pitch', 152, 150, band, under(48)), 2, 3.7), {
    kind: 'steady',
    text: 'steady since last time',
  });
  assert.deepEqual(deltaWords(read('pitch', 180, 150, band, under(20)), 30, 3.7), {
    kind: 'toward',
    text: '30 Hz toward your band since last time',
  });
  assert.deepEqual(deltaWords(read('pitch', 166, 164, PITCH, inside), 2, 3.7), {
    kind: 'steady',
    text: 'steady since last time',
  });
});

test('the same pitch and dispersion changes clear the floors on longer recordings', () => {
  const pitch = read('pitch', 160, 150, PITCH, under(5));
  const resonance = read('resonance', 1000, 1100, RESONANCE, under(175));
  assert.equal(deltaWords(pitch, 10, 3.7)?.text, 'steady since last time');
  assert.equal(deltaWords(pitch, 10, 48)?.text, '10 Hz toward your band since last time');
  assert.equal(deltaWords(resonance, 100, 3.7)?.text, 'steady since last time');
  assert.equal(
    deltaWords(resonance, 100, 48)?.text,
    '100 Hz further from your band since last time'
  );

  const resonanceCm = read('resonance', 17.5, 15.9, { low: 13.5, high: 14.9 }, null, 'cm');
  assert.equal(
    deltaWords(resonanceCm, 100, 48)?.text,
    '1.6 cm further from your band since last time'
  );
});

test('above the floor the delta compares distances to the band', () => {
  assert.deepEqual(deltaWords(read('pitch', 180, 150, PITCH, inside), 30, 3.7), {
    kind: 'inside',
    text: 'moved inside since last time',
  });
  // Moving within the band changes no distance.
  assert.deepEqual(deltaWords(read('pitch', 230, 180, PITCH, inside), 50, 3.7), {
    kind: 'steady',
    text: 'steady since last time',
  });
  // Crossing from under the band to over it by the same distance is no nearer.
  assert.deepEqual(deltaWords(read('pitch', 265, 155, PITCH, under(10)), 110, 3.7), {
    kind: 'steady',
    text: 'steady since last time',
  });
});

test('without a band the delta is the plain change, and without two values there is none', () => {
  assert.deepEqual(deltaWords(read('pitch', 223, 212, null, null), 11, 48), {
    kind: 'plain',
    text: '11 Hz higher than last time',
  });
  assert.deepEqual(deltaWords(read('resonance', 1129, 1129.4, null, null), 0.4, 48), {
    kind: 'steady',
    text: 'steady since last time',
  });
  assert.equal(deltaWords(read('pitch', 223, null, PITCH, inside), 0, 48), null);
  assert.equal(deltaWords(read('pitch', null, 212, PITCH, null), 0, 48), null);
});

test('the headline names every banded metric and groups those with the same phrase', () => {
  assert.equal(
    headline([
      read('pitch', 219, null, PITCH, inside),
      read('resonance', 1129, null, RESONANCE, under(46)),
      read('expressiveness', 4.2, null, EXPRESSIVENESS, inside),
    ]),
    'Your pitch and expressiveness sat inside your bands; your resonance sat 46 Hz under your band.'
  );
  assert.equal(
    headline([
      read('pitch', 219, null, PITCH, inside),
      read('resonance', 1200, null, RESONANCE, inside),
      read('expressiveness', 4.2, null, EXPRESSIVENESS, inside),
    ]),
    'Your pitch, resonance and expressiveness all sat inside your bands.'
  );
  assert.equal(
    headline([
      read('pitch', 219, null, PITCH, inside),
      read('resonance', 1200, null, RESONANCE, inside),
      read('expressiveness', null, null, EXPRESSIVENESS, null),
    ]),
    'Your pitch and resonance both sat inside your bands.'
  );
  assert.equal(
    headline([read('resonance', 1320, null, RESONANCE, near(20, 'over'))]),
    'Your resonance sat near your band, 20 Hz over.'
  );
});

test('tracking only, the headline states pitch and resonance', () => {
  assert.equal(
    headline([
      read('pitch', 223, null, null, null),
      read('resonance', 1129, null, null, null),
      read('expressiveness', 4.2, null, null, null),
    ]),
    'Your pitch was 223 Hz and your resonance 1129 Hz.'
  );
  assert.equal(
    headline([read('resonance', 14.0, null, null, null, 'cm')]),
    'Your resonance was 14.0 cm.'
  );
  assert.equal(headline([read('pitch', null, null, null, null)]), null);
});
