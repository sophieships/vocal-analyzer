// The words of Home's headline, deltas and Next card (home-logic.ts), on the demo profile:
// 165-255 Hz, 1175-1300 Hz and 3.0-6.0 ST.
import assert from 'node:assert/strict';
import test from 'node:test';
import { deltaWords, focusMetric, headline, minutesText, nextAction, sinceLastTime, type MetricRead } from '../../web/app/home-logic';

const PITCH = { low: 165, high: 255 };
const RESONANCE = { low: 1175, high: 1300 };
const EXPRESSIVENESS = { low: 3, high: 6 };

function read(metric: MetricRead['metric'], value: number | null, prior: number | null, band: MetricRead['band'],
  status: MetricRead['status'], unit = metric === 'expressiveness' ? 'ST' : 'Hz'): MetricRead {
  return { metric, value, prior, band, status, unit };
}
const inside = { state: 'in', side: null, distance: 0 } as const;
const under = (distance: number) => ({ state: 'out', side: 'under', distance }) as const;
const near = (distance: number, side: 'under' | 'over') => ({ state: 'near', side, distance }) as const;

test('the delta compares the distance to the band with the previous recording', () => {
  assert.deepEqual(deltaWords(read('pitch', 144, 123, PITCH, under(21))),
    { kind: 'toward', text: '21 Hz toward your band since last time' });
  assert.deepEqual(deltaWords(read('resonance', 1129, 1150, RESONANCE, under(46))),
    { kind: 'away', text: '21 Hz further from your band since last time' });
  assert.deepEqual(deltaWords(read('expressiveness', 4.2, 2.5, EXPRESSIVENESS, inside)),
    { kind: 'inside', text: 'moved inside since last time' });
  // Moving within the band changes no distance.
  assert.deepEqual(deltaWords(read('pitch', 230, 180, PITCH, inside)), { kind: 'steady', text: 'steady since last time' });
  // Crossing from under the band to over it by the same distance is no nearer.
  assert.deepEqual(deltaWords(read('pitch', 265, 155, PITCH, under(10))), { kind: 'steady', text: 'steady since last time' });
  assert.deepEqual(deltaWords(read('expressiveness', 2.6, 2.5, EXPRESSIVENESS, near(0.4, 'under'))),
    { kind: 'toward', text: '0.1 ST toward your band since last time' });
});

test('without a band the delta is the plain change, and without two values there is none', () => {
  assert.deepEqual(deltaWords(read('pitch', 223, 212, null, null)), { kind: 'plain', text: '11 Hz higher than last time' });
  assert.deepEqual(deltaWords(read('expressiveness', 3.7, 4.2, null, null)), { kind: 'plain', text: '0.5 ST lower than last time' });
  assert.deepEqual(deltaWords(read('resonance', 1129, 1129.4, null, null)), { kind: 'plain', text: 'steady since last time' });
  assert.equal(deltaWords(read('pitch', 223, null, PITCH, inside)), null);
  assert.equal(deltaWords(read('pitch', null, 212, PITCH, null)), null);
});

test("a phone's one line names the metrics with the same change together, a change first", () => {
  // Resonance 46 -> 25 Hz under; pitch and expressiveness inside both times.
  assert.deepEqual(sinceLastTime([
    read('pitch', 230, 180, PITCH, inside),
    read('resonance', 1150, 1129, RESONANCE, near(25, 'under')),
    read('expressiveness', 4.2, 4.0, EXPRESSIVENESS, inside),
  ]), [
    { kind: 'toward', text: 'resonance 21 Hz toward your band' },
    { kind: 'steady', text: 'pitch and expressiveness steady' },
  ]);
  // Pitch 42 -> 21 Hz under and resonance 46 -> 25 Hz under; expressiveness 0.2 -> 0.5 ST under.
  assert.deepEqual(sinceLastTime([
    read('pitch', 144, 123, PITCH, under(21)),
    read('resonance', 1150, 1129, RESONANCE, near(25, 'under')),
    read('expressiveness', 2.5, 2.8, EXPRESSIVENESS, near(0.5, 'under')),
  ]), [
    { kind: 'toward', text: 'pitch and resonance 21 Hz toward your band' },
    { kind: 'away', text: 'expressiveness 0.3 ST further from your band' },
  ]);
  // Expressiveness without a band is steady beside a banded steady pitch.
  assert.deepEqual(sinceLastTime([
    read('pitch', 230, 180, PITCH, inside),
    read('resonance', 1180, 1150, RESONANCE, inside),
    read('expressiveness', 4.2, 4.21, null, null),
  ]), [
    { kind: 'inside', text: 'resonance moved inside' },
    { kind: 'steady', text: 'pitch and expressiveness steady' },
  ]);
});

test("tracking only, the phone's line is the raw changes, and without a previous recording it is empty", () => {
  assert.deepEqual(sinceLastTime([
    read('pitch', 223, 212, null, null),
    read('resonance', 1129, 1129.4, null, null),
    read('expressiveness', 4.2, 3.7, null, null),
  ]), [
    { kind: 'plain', text: 'pitch 11 Hz higher' },
    { kind: 'plain', text: 'expressiveness 0.5 ST higher' },
    { kind: 'plain', text: 'resonance steady' },
  ]);
  assert.deepEqual(sinceLastTime([read('pitch', 223, null, PITCH, inside), read('resonance', 1129, null, RESONANCE, under(46))]), []);
});

test('the headline names every banded metric and groups those with the same phrase', () => {
  assert.equal(headline([
    read('pitch', 219, null, PITCH, inside),
    read('resonance', 1129, null, RESONANCE, under(46)),
    read('expressiveness', 4.2, null, EXPRESSIVENESS, inside),
  ]), 'Your pitch and expressiveness sat inside your bands; your resonance sat 46 Hz under your band.');
  assert.equal(headline([
    read('pitch', 219, null, PITCH, inside),
    read('resonance', 1200, null, RESONANCE, inside),
    read('expressiveness', 4.2, null, EXPRESSIVENESS, inside),
  ]), 'Your pitch, resonance and expressiveness all sat inside your bands.');
  assert.equal(headline([
    read('pitch', 219, null, PITCH, inside),
    read('resonance', 1200, null, RESONANCE, inside),
    read('expressiveness', null, null, EXPRESSIVENESS, null),
  ]), 'Your pitch and resonance both sat inside your bands.');
  assert.equal(headline([read('resonance', 1320, null, RESONANCE, near(20, 'over'))]),
    'Your resonance sat near your band, 20 Hz over.');
});

test('tracking only, the headline states pitch and resonance', () => {
  assert.equal(headline([
    read('pitch', 223, null, null, null),
    read('resonance', 1129, null, null, null),
    read('expressiveness', 4.2, null, null, null),
  ]), 'Your pitch was 223 Hz and your resonance 1129 Hz.');
  assert.equal(headline([read('resonance', 14.0, null, null, null, 'cm')]), 'Your resonance was 14.0 cm.');
  assert.equal(headline([read('pitch', null, null, null, null)]), null);
});

test('the focus is the metric furthest outside its band as a share of the nearer edge', () => {
  // 21 / 165 = 13 % against 46 / 1175 = 4 %.
  assert.equal(focusMetric([read('pitch', 144, null, PITCH, under(21)), read('resonance', 1129, null, RESONANCE, under(46))]), 'pitch');
  // 10 / 165 = 6 % against 120 / 1175 = 10 %.
  assert.equal(focusMetric([read('pitch', 155, null, PITCH, under(10)), read('resonance', 1055, null, RESONANCE, under(120))]), 'resonance');
  assert.equal(focusMetric([read('pitch', 200, null, PITCH, inside)]), null);
});

test('the plan length is the sum of its stages in whole minutes', () => {
  assert.equal(minutesText([{ durationS: 120 }, { durationS: 180 }, { durationS: 120 }, { durationS: 120 }]), '9 minutes');
  assert.equal(minutesText([{ durationS: 60 }]), '1 minute');
  assert.equal(minutesText([{ durationS: 20 }, { durationS: null }]), '1 minute');
});

const PLAN = { title: 'Bright & steady', stages: [
  { stageKind: 'warmup', title: 'Warmup — straw hum', durationS: 120 },
  { stageKind: 'drill', title: 'Brightness', durationS: 180 },
  { stageKind: 'phrase', title: 'Phrase — read a line', durationS: 120 },
  { stageKind: 'carryover', title: 'Carryover', durationS: 120 },
] };

test('Next offers the plan for the focus metric, or the phrase stage when tracking only', () => {
  assert.deepEqual(nextAction(PLAN, [read('resonance', 1129, null, RESONANCE, under(46))]), {
    title: 'Bright & steady', caption: '9 minutes, for resonance.', sentence: 'For resonance, the one furthest from your band.',
  });
  assert.deepEqual(nextAction(PLAN, [read('pitch', 200, null, PITCH, inside)]), {
    title: 'Bright & steady', caption: '9 minutes.', sentence: 'Your last recording sat inside every band.',
  });
  assert.deepEqual(nextAction(PLAN, [read('pitch', 223, null, null, null)]), {
    title: 'Phrase — read a line', caption: '2 minutes.', sentence: 'Read one line aloud.',
  });
  assert.equal(nextAction(null, [read('pitch', 200, null, PITCH, inside)]), null);
});
