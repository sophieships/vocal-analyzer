// Practice days on the trend: which takes share a day, and which values count toward it.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import test, { type TestContext } from 'node:test';
import { trendSection, type TrendInput } from '../../web/app/progress/trend';
import {
  clusterPractice,
  compareEligible,
  practiceSeries,
  scaleUncertainty,
} from '../../web/app/progress/trend-math';

// A zone behind UTC, so an evening take falls on the next UTC date.
process.env.TZ = 'America/Los_Angeles';

test('afternoon and evening takes on one local day are one practice session', () => {
  // 16:30 and 17:30 in Los Angeles (UTC-7 in July) are 23:30 and 00:30 UTC.
  const clusters = clusterPractice([
    { id: 'evening', timestamp: '2026-07-11T00:30:00Z', exercise: 'Glide' },
    { id: 'afternoon', timestamp: '2026-07-10T23:30:00Z', exercise: 'Glide' },
  ]);
  assert.deepEqual(
    clusters.map((c) => c.takeCount),
    [2]
  );
});

test('a practice session is dated by its newest take, in either listed order', () => {
  const early = { id: 'early', timestamp: '2026-07-10T17:00:00Z', exercise: 'Glide' };
  const late = { id: 'late', timestamp: '2026-07-10T21:00:00Z', exercise: 'Glide' };
  for (const records of [
    [late, early],
    [early, late],
  ])
    assert.equal(clusterPractice(records)[0].at, Date.parse(late.timestamp));
});

test('a take without a pitch or a target leaves the medians alone, and 0% counts', () => {
  const take = (id: string, pitch: number | null, percent: number | null) => ({
    id,
    timestamp: '2026-07-10T18:00:00Z',
    exercise: 'Glide',
    median_pitch_hz: pitch,
    percent_in_target: percent,
  });
  const [unscored] = clusterPractice([take('a', 200, 60), take('b', null, null)]);
  assert.equal(unscored.medianPitchHz, 200);
  assert.equal(unscored.medianPercentInTarget, 60);
  // The median of 0 and 60 is 30.
  const [missed] = clusterPractice([take('a', 200, 60), take('b', 200, 0)]);
  assert.equal(missed.medianPercentInTarget, 30);
});

test('the compare link opens the widest pair recorded on one setup', () => {
  const session = (id: string, day: number, setup: string) => ({
    id,
    timestamp: new Date(Date.UTC(2026, 0, 1 + day, 20)).toISOString(),
    record_id: null,
    audio_info: { sample_rate: 16000, setup_fingerprint: setup.repeat(32) },
  });
  // Setup a spans days 0 to 20; setup b spans days 10 to 40, ten days wider.
  const pair = compareEligible([
    session('b-late', 40, 'b'),
    session('a-late', 20, 'a'),
    session('b-early', 10, 'b'),
    session('a-early', 0, 'a'),
  ] as never);
  assert.deepEqual(pair, { aId: 'b-early', bId: 'b-late' });
});

test('an unknown voiced time uses the short-recording threshold', () => {
  // The floor at 7.78 s and below is 6.12%, shown to one decimal.
  const note = scaleUncertainty([{ id: 'a', resonance_scale_voiced_s: null }] as never);
  assert.match(note ?? '', /under about 6\.1% .*assumes short recordings\.$/);
});

test('an undated practice take is left off the All chart', (t: TestContext) => {
  const { JSDOM } = createRequire(new URL('../web_golden/package.json', import.meta.url))('jsdom');
  const previous = globalThis.document;
  globalThis.document = new JSDOM('<body></body>').window.document;
  t.after(() => (globalThis.document = previous));
  // A restored backup can carry a practice record whose time does not parse.
  const undated = { id: 'x', timestamp: 'not-a-date', exercise: 'Glide', median_pitch_hz: 170 };
  const dated = { ...undated, id: 'y', timestamp: '2026-01-10T20:00:00Z', median_pitch_hz: 180 };
  assert.deepEqual(
    practiceSeries(clusterPractice([undated, dated]), 'f0').map((p) => p.v),
    [180]
  );
  const result = trendSection({
    sessions: [1, 20].map((day) => ({
      id: String(day),
      timestamp: new Date(Date.UTC(2026, 0, day, 20)).toISOString(),
      headlines: { f0: 150 + day },
      audio_info: { sample_rate: 16000, setup_fingerprint: 'a'.repeat(32) },
    })),
    field: 'f0',
    practiceRecords: [undated, dated],
    targets: {},
    nearMargins: {},
    resonanceUnit: 'hz',
    similarity: null,
    range: 'all',
    now: Date.UTC(2026, 0, 21),
    onField() {},
    onRange() {},
  } as unknown as TrendInput)!;
  assert.doesNotMatch((result.chart as Element).outerHTML, /NaN/);
});
