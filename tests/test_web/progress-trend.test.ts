// The trend's value axis (web/app/progress/trend.ts trendDomain), worked by hand on the demo profile:
// 165-255 Hz, 1175-1300 Hz and 3.0-6.0 ST.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import test, { type TestContext } from 'node:test';
import { trendDomain, trendSection, type TrendInput } from '../../web/app/progress/trend';
import { compareEligible, scaleUncertainty } from '../../web/app/progress/trend-math';
import context from '../fixtures/web/take_context.json';
import { validate } from '../../web/app/application/contracts';

test('the Progress link skips a reading with a different passage and disappears if none match', () => {
  const sessions = [
    { id: 'one', record_id: 'take-1', timestamp: '2026-01-01' },
    { id: 'two', record_id: 'take-2', timestamp: '2026-02-01' },
    { id: 'three', record_id: 'take-3', timestamp: '2026-03-01' },
  ];
  const take = validate('TakeContext', {
    ...context,
    exercise: { ...context.exercise, id: 'phrase-read' },
    supplied: { ...context.supplied, passage_id: 'custom-1c8da3d098163095' },
  });
  const records = [
    { id: 'take-1', exercise_id: 'phrase-read', timestamp: '2026-01-01' },
    { id: 'take-2', exercise_id: 'phrase-read', timestamp: '2026-02-01' },
    { id: 'take-3', exercise_id: 'phrase-read', timestamp: '2026-03-01', context: take },
  ];
  assert.deepEqual(compareEligible(sessions, records), { aId: 'one', bId: 'two' });
  assert.equal(compareEligible([sessions[0], sessions[2]], records), null);
  assert.deepEqual(
    compareEligible(sessions, [{ ...records[0], context: take }, ...records.slice(1)]),
    {
      aId: 'one',
      bId: 'three',
    }
  );
});

test('a band draws the band plus one band width on each side, whatever the values', () => {
  // 1 ST of near margin: 165 / 2^(1/12) = 155.74 and 255 * 2^(1/12) = 270.16, both inside 75-345.
  assert.deepEqual(
    trendDomain([150, 190, 360], { low: 165, high: 255 }, { low: 155.74, high: 270.16 }),
    { min: 75, max: 345 }
  );
  assert.deepEqual(trendDomain([1200], { low: 1175, high: 1300 }, { low: 1141.1, high: 1338.6 }), {
    min: 1050,
    max: 1425,
  });
});

test('the band domain never goes below zero', () => {
  assert.deepEqual(trendDomain([4], { low: 3, high: 6 }, { low: 2.5, high: 6.5 }), {
    min: 0,
    max: 9,
  });
});

test("a narrow band's near boundary widens the domain", () => {
  // 145-146 Hz is 1 Hz wide; its near boundary 136.86-154.68 reaches past 144-147.
  assert.deepEqual(trendDomain([145], { low: 145, high: 146 }, { low: 136.86, high: 154.68 }), {
    min: 136.86,
    max: 154.68,
  });
});

test('without a band the domain spans the values plus a tenth of their spread', () => {
  const domain = trendDomain([212, 223], null, null);
  assert.equal(domain.min.toFixed(1), '210.9');
  assert.equal(domain.max.toFixed(1), '224.1');
});

test('one value without a band still spans a range', () => {
  // A twentieth of 200 Hz, 10 Hz, on each side.
  assert.deepEqual(trendDomain([200, 200], null, null), { min: 190, max: 210 });
});

test('the shortcut selects the widest pair without a setup mismatch', () => {
  const sessions = [
    { id: 'a', timestamp: '2026-01-01', audio_info: { sample_rate: 16000 } },
    { id: 'b', timestamp: '2026-02-01', audio_info: { sample_rate: 16000 } },
    { id: 'c', timestamp: '2026-03-01', audio_info: { sample_rate: 48000 } },
  ];
  assert.deepEqual(compareEligible(sessions), { aId: 'a', bId: 'b' });
  assert.equal(compareEligible(sessions.slice(1)), null);
});

function renderTrend(
  t: TestContext,
  sessions: TrendInput['sessions'],
  practiceRecords: TrendInput['practiceRecords'] = []
) {
  const { JSDOM } = createRequire(new URL('../web_golden/package.json', import.meta.url))('jsdom');
  const { window } = new JSDOM('<body></body>');
  const previous = globalThis.document;
  globalThis.document = window.document;
  t.after(() => {
    globalThis.document = previous;
    window.close();
  });
  return (field: string, range: TrendInput['range'] = 'all') =>
    trendSection({
      sessions,
      field,
      practiceRecords,
      targets: {},
      nearMargins: {},
      resonanceUnit: 'hz',
      similarity: null,
      range,
      now: Date.now(),
      onField() {},
      onRange() {},
    })!;
}

const path = (chart: Element) =>
  chart.querySelector('.va-trend-chart__line--recordings')!.getAttribute('d')!.match(/[LM]/g);

test('an uncertain pitch stands alone between readings without breaking the resonance line', (t) => {
  const sessions: TrendInput['sessions'] = [30, 20, 10, 1].map((day) => ({
    id: String(day),
    timestamp: new Date(2026, 0, day, 12).toISOString(),
    headlines: { f0: 150 + day, formant_dispersion: 980 + day },
    audio_info: { sample_rate: 16000, setup_fingerprint: 'a'.repeat(32) },
    pitch_confidence: day === 1 ? 'high' : day === 20 ? 'low' : 'moderate',
  }));
  const draw = renderTrend(t, sessions);
  const pitch = draw('f0').chart;
  assert.deepEqual(path(pitch), ['M', 'L', 'M', 'M']);
  assert.equal(pitch.querySelectorAll('.va-trend-chart__dot').length, 4);
  assert.match(pitch.textContent, /Pitch over time.*low confidence/);
  assert.doesNotMatch(pitch.textContent, /Recording setup|measurement variation/);
  assert.equal(pitch.querySelector('a')?.getAttribute('href'), '#recordings/1/vs/30');
  assert.deepEqual(path(draw('formant_dispersion').chart), ['M', 'L', 'L', 'L']);
});

test('an empty range names the missing reading, not missing recordings', (t) => {
  const draw = renderTrend(t, [
    { id: 'a', timestamp: new Date().toISOString(), headlines: { f0: 180 } },
  ]);
  assert.equal(draw('f0', '30').chart.querySelectorAll('.va-trend-chart__dot').length, 1);
  assert.equal(
    draw('formant_dispersion', '30').chart.querySelector('.va-trend__empty')?.textContent,
    'No resonance reading to show for the last 30 days.'
  );
});

test('a later change in conditions does not hide or recount an earlier microphone change', (t) => {
  const sessions: TrendInput['sessions'] = [30, 20, 10].map((day) => ({
    id: String(day),
    timestamp: new Date(2026, 0, day, 12).toISOString(),
    headlines: { f0: 150 + day },
    audio_info: {
      sample_rate: 16000,
      setup_fingerprint: (day === 10 ? 'a' : 'b').repeat(32),
      noise_floor_dbfs: day === 30 ? -40 : -70,
    },
  }));
  const text = renderTrend(t, sessions)('f0').chart.textContent;
  assert.match(text, /Recording setup changed on Jan 20\. /);
  assert.match(text, /Recording conditions changed on Jan 30\. /);
  assert.doesNotMatch(text, /most recently/);
});

test('untagged uploads leave chart gaps but keep Blind takes since the microphone changed', (t) => {
  const date = (day: number) => new Date(2026, 0, day, 12).toISOString();
  const sessions = [31, 30, 20, 10, 1].map((day) => ({
    id: String(day),
    timestamp: date(day),
    headlines: { f0: 150 + day },
    audio_info: {
      sample_rate: 16000,
      setup_fingerprint: day >= 30 ? null : (day === 1 ? 'a' : 'b').repeat(32),
    },
  }));
  const records: TrendInput['practiceRecords'] = [4, 11, 25, 31].map((day) => ({
    id: String(day),
    timestamp: date(day),
    feedback_mode: 'blind',
    stage_kind: 'carryover',
  }));
  const { chart, summaries } = renderTrend(t, sessions, records)('f0');
  assert.deepEqual(path(chart), ['M', 'M', 'L', 'M', 'M']);
  assert.match(chart.textContent, /Recording setup changed.*Recording setup unknown/);
  assert.match(summaries[0], /Blind carryover in spontaneous speech · 3 takes/);
});

test('pitch and resonance show both points without a change estimate at either duration boundary', (t) => {
  const audio_info = { sample_rate: 16000, setup_fingerprint: 'a'.repeat(32) };
  for (const duration_seconds of [3.69, 3.71, 47.99, 48.01]) {
    const draw = renderTrend(t, [
      {
        id: 'a',
        timestamp: '2026-01-01',
        audio_info,
        duration_seconds,
        headlines: { f0: 130, formant_dispersion: 980 },
      },
      {
        id: 'b',
        timestamp: '2026-01-31',
        audio_info,
        duration_seconds: 60,
        headlines: { f0: 170, formant_dispersion: 1230 },
      },
    ]);
    for (const field of ['f0', 'formant_dispersion']) {
      const { chart } = draw(field);
      assert.deepEqual(path(chart), ['M', 'L']);
      assert.equal(chart.querySelectorAll('.va-trend-chart__dot').length, 2);
      assert.match(chart.textContent!, /over time/);
      assert.doesNotMatch(chart.textContent!, /measurement variation/);
    }
  }
});

test('resonance scale still uses the shorter voiced time of the latest pair', () => {
  const sessions = [1, 40, 45].map((resonance_scale_voiced_s, i) => ({
    id: String(i),
    timestamp: '2026-01-0' + (i + 1),
    resonance_scale_voiced_s,
  }));
  assert.match(scaleUncertainty(sessions)!, /3.2%/);
  assert.match(scaleUncertainty(sessions.slice(0, 2))!, /6.1%/);
});
