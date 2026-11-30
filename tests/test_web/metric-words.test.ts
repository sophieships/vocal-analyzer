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

test('the delta compares the distance to the band with the previous recording', () => {
  assert.deepEqual(deltaWords(read('pitch', 144, 123, PITCH, under(21))), {
    kind: 'toward',
    text: '21 Hz toward your band since last time',
  });
  assert.deepEqual(deltaWords(read('resonance', 1129, 1150, RESONANCE, under(46))), {
    kind: 'away',
    text: '21 Hz further from your band since last time',
  });
  assert.deepEqual(deltaWords(read('expressiveness', 4.2, 2.5, EXPRESSIVENESS, inside)), {
    kind: 'inside',
    text: 'moved inside since last time',
  });
  // Moving within the band changes no distance.
  assert.deepEqual(deltaWords(read('pitch', 230, 180, PITCH, inside)), {
    kind: 'steady',
    text: 'steady since last time',
  });
  // Crossing from under the band to over it by the same distance is no nearer.
  assert.deepEqual(deltaWords(read('pitch', 265, 155, PITCH, under(10))), {
    kind: 'steady',
    text: 'steady since last time',
  });
  assert.deepEqual(
    deltaWords(read('expressiveness', 2.6, 2.5, EXPRESSIVENESS, near(0.4, 'under'))),
    { kind: 'toward', text: '0.1 ST toward your band since last time' }
  );
});

test('without a band the delta is the plain change, and without two values there is none', () => {
  assert.deepEqual(deltaWords(read('pitch', 223, 212, null, null)), {
    kind: 'plain',
    text: '11 Hz higher than last time',
  });
  assert.deepEqual(deltaWords(read('expressiveness', 3.7, 4.2, null, null)), {
    kind: 'plain',
    text: '0.5 ST lower than last time',
  });
  assert.deepEqual(deltaWords(read('resonance', 1129, 1129.4, null, null)), {
    kind: 'plain',
    text: 'steady since last time',
  });
  assert.equal(deltaWords(read('pitch', 223, null, PITCH, inside)), null);
  assert.equal(deltaWords(read('pitch', null, 212, PITCH, null)), null);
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
