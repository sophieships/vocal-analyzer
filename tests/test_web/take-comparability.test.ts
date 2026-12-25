// Which earlier takes a take is compared with (docs/design/adaptive-pitch-target.md, "Comparisons"):
// only those with the same scoring, goal, anchor to 0.1 Hz and feedback exposure. The goal's
// identity is its effective bands and directions (GLOSSARY.md, "Comparison identity").
import assert from 'node:assert/strict';
import test from 'node:test';
import type { Contracts } from '../../web/app/application/contracts';
import { comparableContexts, createTakeContext } from '../../web/app/practice/take-context';
import type { TakeContext } from '../../web/app/practice/take-context';
import { context } from './take-context-fixture';

// Whether a take that differs from the fixture's only by `edit` is compared with it.
function comparable(edit: (take: TakeContext) => void) {
  const other = context();
  edit(other);
  return comparableContexts(context(), other);
}

test('a take made under another goal, or scored another way, is not compared', () => {
  assert.equal(
    comparable(() => {}),
    true
  );
  assert.equal(
    comparable((take) => {
      take.target.goal_fingerprint = 'cccccccccccccccc';
    }),
    false
  );
  assert.equal(
    comparable((take) => {
      take.score_method!.score_version = 'exercise-score-v2';
    }),
    false
  );
});

test('takes compare when their anchors agree to a tenth of a hertz', () => {
  // The fixture's anchor is 180 Hz: 180.04 rounds to 180.0 and 180.1 stays 180.1.
  const anchored = (hz: number | null) =>
    comparable((take) => {
      take.target.anchor_hz = hz;
    });
  assert.equal(anchored(180.04), true);
  assert.equal(anchored(180.1), false);
  assert.equal(anchored(null), false);
});

test('hiding the feedback on another line is another exposure', () => {
  const lines = (first: 'guide' | 'blind', second: 'guide' | 'blind') => {
    const take = context();
    take.supplied.text_ids = ['one', 'two'];
    take.feedback.intervals = [
      { sequence_id: 'lines', segment_id: 'one', start_s: 0, end_s: 2, mode: first },
      { sequence_id: 'lines', segment_id: 'two', start_s: 2, end_s: 4, mode: second },
    ];
    return take;
  };
  assert.equal(comparableContexts(lines('guide', 'blind'), lines('guide', 'blind')), true);
  assert.equal(comparableContexts(lines('guide', 'blind'), lines('blind', 'guide')), false);
});

type Band = { low: number; high: number };
const start = (pitch: Band, resonance: Band) => {
  const targets: Contracts['Targets'] = {
    targets: { pitch, resonance, expressiveness: null },
    target_directions: { pitch: 'up', resonance: 'up' },
    near_margins: {},
  };
  return createTakeContext(null, null, targets, 'feminine_reference', 'guide', null, null);
};

test('a take keeps its goal, and moving any one edge of either band starts a new comparison', async () => {
  const pitch = { low: 165, high: 255 };
  const resonance = { low: 1175, high: 1300 };
  const first = await start(pitch, resonance);
  assert.equal(first.target.goal_low_hz, 165);
  assert.equal(first.target.goal_high_hz, 255);
  assert.equal(comparableContexts(first, await start(pitch, resonance)), true);
  const moved = {
    'pitch low': await start({ low: 170, high: 255 }, resonance),
    'pitch high': await start({ low: 165, high: 250 }, resonance),
    'resonance low': await start(pitch, { low: 1180, high: 1300 }),
    'resonance high': await start(pitch, { low: 1175, high: 1290 }),
  };
  for (const [edge, take] of Object.entries(moved))
    assert.equal(comparableContexts(first, take), false, edge);
});
