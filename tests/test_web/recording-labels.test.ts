import assert from 'node:assert/strict';
import test from 'node:test';
import { clock, dateLabel, pairLabels } from '../../web/app/recordings-format';

/** Runs `check` as if today were `now`, on a computer in New York. */
function inNewYork(now: string, check: () => void) {
  const zone = process.env.TZ;
  process.env.TZ = 'America/New_York';
  test.mock.timers.enable({ apis: ['Date'], now: Date.parse(now) });
  try {
    check();
  } finally {
    test.mock.timers.reset();
    if (zone === undefined) delete process.env.TZ;
    else process.env.TZ = zone;
  }
}

test('two takes from different days are told apart by their dates, older first', () => {
  const older = { date: 'Jun 7', name: 'Morning' };
  const newer = { date: 'Jun 9', name: 'Evening' };
  assert.deepEqual(pairLabels(older, newer), ['Jun 7', 'Jun 9']);
  // Equal names do not matter when the dates differ.
  assert.deepEqual(pairLabels(older, { ...newer, name: 'Morning' }), ['Jun 7', 'Jun 9']);
});

test('two takes are told apart by name when they share a day or one has no date', () => {
  const older = { date: 'Jun 7', name: 'Morning' };
  const newer = { date: 'Jun 7', name: 'Evening' };
  const names = ['Morning', 'Evening'];
  assert.deepEqual(pairLabels(older, newer), names);
  assert.deepEqual(pairLabels({ ...older, date: null }, newer), names);
  assert.deepEqual(pairLabels(older, { ...newer, date: null }), names);
});

test("a take is dated by the person's own calendar day", () => {
  inNewYork('2026-06-01T12:00:00Z', () => {
    // New York is five hours behind UTC in winter: 03:30 UTC is 22:30 the evening before.
    assert.equal(dateLabel('2026-02-08T03:30:00Z'), 'Feb 7');
    assert.equal(dateLabel('2026-01-01T02:00:00Z'), 'Dec 31, 2025');
  });
});

test('a date outside the current calendar year names its year', () => {
  inNewYork('2026-01-15T12:00:00Z', () => {
    assert.equal(dateLabel('2026-01-02T17:00:00Z'), 'Jan 2');
    assert.equal(dateLabel('2025-12-10T17:00:00Z'), 'Dec 10, 2025');
    assert.equal(dateLabel('2027-02-03T17:00:00Z'), 'Feb 3, 2027');
  });
});

test('every month has its own name', () => {
  const names = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ');
  names.forEach((name, month) =>
    assert.equal(dateLabel(new Date(2020, month, 15)), `${name} 15, 2020`)
  );
});

test('a length counts minutes past an hour and never shows sixty seconds', () => {
  assert.equal(clock(3725), '62:05'); // 62 * 60 + 5
  assert.equal(clock(59.7), '1:00');
});
