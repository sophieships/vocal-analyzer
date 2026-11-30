import assert from 'node:assert/strict';
import test from 'node:test';
import { resolveFeedbackMode } from '../../web/app/session-plan-logic';
import { createSegmentMachine } from '../../web/app/practice/segments-logic';
import type { SegmentSequenceView, SegmentView } from '../../web/app/application/generated';
import { applyFixtureOverrides } from './fixture-overrides';

function sequence<K extends keyof SegmentSequenceView>(
  advance: SegmentView['advance'] = 'manual',
  overrides?: Pick<SegmentSequenceView, K>
): SegmentSequenceView {
  return applyFixtureOverrides<SegmentSequenceView>(
    {
      id: 'seq',
      title: 'Sequence',
      end: 'stop',
      start: 'first',
      segments: [
        { id: 'A', advance },
        { id: 'B', advance },
        { id: 'C', advance },
      ],
    },
    overrides
  );
}
const frame = (timestamp_s: number, duration_s = 0.02) => ({ timestamp_s, duration_s });
const score = { metric: 'pitch_hz', observed_value: 180, within_target: true };
function feed(machine: ReturnType<typeof createSegmentMachine>, count: number, start = 0) {
  for (let i = 0; i < count; i++) machine.onFrame(frame(start + i / 50), score, true);
}
const seconds = (value: number) => Number(value.toFixed(9));

test('manual backtracking opens three intervals and has no automatic advance', () => {
  const m = createSegmentMachine(sequence());
  m.startTake();
  feed(m, 100);
  assert.equal(m.current().id, 'A');
  m.next(3);
  m.previous(4);
  assert.deepEqual(
    m.intervals().map((r) => [r.segment_id, r.start_s, r.end_s]),
    [
      ['A', 0, 3],
      ['B', 3, 4],
      ['A', 4, null],
    ]
  );
});

test('idle moves open no intervals and stop holds the last segment', () => {
  const m = createSegmentMachine(sequence());
  m.next(0);
  assert.equal(m.current().id, 'B');
  assert.deepEqual(m.intervals(), []);
  m.next(0);
  assert.equal(m.next(0), false);
  assert.equal(m.current().id, 'C');
});

test('steady advances at capture 2.00 when the completing frame is delivered later', () => {
  const m = createSegmentMachine(sequence('steady'));
  m.startTake();
  feed(m, 99);
  m.onFrame(frame(1.98), score, true);
  assert.equal(m.current().id, 'B');
  assert.equal(m.intervals()[0].end_s, 2);
  feed(m, 50, 2);
  assert.equal(seconds(m.acceptedSeconds('B')), 1);
});

test('99 accepted frames followed by capture 10 restarts steady at 0.02', () => {
  const m = createSegmentMachine(sequence('steady'));
  m.startTake();
  feed(m, 99);
  m.onFrame(frame(10), score, true);
  assert.equal(m.current().id, 'A');
  assert.equal(m.steadySeconds(), 0.02);
});

test('an accepted out-of-target frame at 1.5 resets steady', () => {
  const m = createSegmentMachine(sequence('steady'));
  m.startTake();
  feed(m, 75);
  m.onFrame(frame(1.5), { ...score, within_target: false }, true);
  assert.equal(m.steadySeconds(), 0);
  feed(m, 25, 1.52);
  assert.equal(seconds(m.steadySeconds()), 0.5);
  assert.equal(m.current().id, 'A');
});

for (const unvoiced of [false, true])
  for (const gap of [0.49, 0.51]) {
    test(`${gap}s ${unvoiced ? 'unvoiced' : 'missing'} capture ${gap > 0.5 ? 'resets' : 'preserves'} steady`, () => {
      const m = createSegmentMachine(sequence('steady'));
      m.startTake();
      feed(m, 99);
      if (unvoiced)
        for (let i = 0; i < gap * 100; i++) m.onFrame(frame(1.98 + i / 100, 0.01), score, false);
      m.onFrame(frame(1.98 + gap), score, true);
      assert.equal(m.current().id, gap > 0.5 ? 'A' : 'B');
      assert.equal(m.steadySeconds(), gap > 0.5 ? 0.02 : 0);
    });
  }

test('loop stamps the pass boundary, jumps once, wraps and accepts manual next', () => {
  const m = createSegmentMachine(sequence('loop', { end: 'wrap' }), { duration_s: 10 });
  m.startTake();
  m.onFrame(frame(9.98), score, true);
  assert.equal(m.current().id, 'A');
  m.onFrame(frame(10.02), score, true);
  assert.equal(m.current().id, 'B');
  assert.equal(m.intervals()[0].end_s, 10);
  m.next(11);
  assert.equal(m.current().id, 'C');
  m.onFrame(frame(20.02), score, true);
  assert.equal(m.current().id, 'A');
  const jump = createSegmentMachine(sequence('loop', { end: 'wrap' }), { duration_s: 10 });
  jump.startTake();
  jump.onFrame(frame(30.02), score, true);
  assert.equal(jump.current().id, 'B');
  assert.equal(jump.intervals()[0].end_s, 30);
  jump.onFrame(frame(30.04), score, true);
  assert.equal(jump.current().id, 'B');
});

test('take advances once after Stop and interruption leaves the cursor', () => {
  const m = createSegmentMachine(sequence('take', { end: 'wrap' }));
  m.startTake();
  m.onTakeEnd(2, true);
  m.onTakeEnd(2, true);
  assert.equal(m.current().id, 'B');
  m.startTake();
  assert.equal(m.current().id, 'B');
  m.onTakeEnd(1, false);
  assert.equal(m.current().id, 'B');
  m.startTake();
  m.onTakeEnd(2, true);
  assert.equal(m.current().id, 'C');
});

test('daily selects by local calendar day and keeps each sequence cursor for a visit', () => {
  let date = new Date(1970, 0, 1, 23);
  const cursors = new Map<string, number>();
  const options = { now: () => date, cursors };
  const seq = sequence('take', { end: 'wrap', start: 'daily' });
  const m = createSegmentMachine(seq, options);
  assert.equal(m.current().id, 'A');
  m.startTake();
  m.onTakeEnd(2, true);
  m.startTake();
  assert.equal(m.current().id, 'B');
  m.onTakeEnd(2, true);
  assert.equal(m.current().id, 'C');
  date = new Date(1970, 0, 2, 1);
  assert.equal(createSegmentMachine(seq, options).current().id, 'C');
  assert.equal(createSegmentMachine(seq, { now: () => date }).current().id, 'B');
});

test('finish freezes the highlight and records complete; Stop alone is incomplete', () => {
  const m = createSegmentMachine(sequence('manual', { end: 'finish' }));
  m.startTake();
  m.onTakeEnd(3, true);
  assert.equal(m.outcome(), 'incomplete');
  m.startTake();
  m.finish(2);
  m.next(3);
  m.previous(3);
  assert.equal(m.current().id, 'A');
  assert.equal(m.intervals()[0].end_s, 2);
  m.onTakeEnd(3, true);
  assert.equal(m.outcome(), 'complete');
});

test('scores delivered after Stop but before the take settles still advance steady', () => {
  const m = createSegmentMachine(sequence('steady'));
  m.startTake();
  feed(m, 150);
  m.onTakeEnd(3, true);
  assert.deepEqual(
    m.intervals().map((row) => [row.segment_id, row.start_s, row.end_s]),
    [
      ['A', 0, 2],
      ['B', 2, 3],
    ]
  );
  assert.equal(seconds(m.acceptedSeconds('A')), 2);
  assert.equal(seconds(m.acceptedSeconds('B')), 1);
});

test('fifty late frames captured 1.00–1.98 attribute one second before the capture 3 boundary', () => {
  const m = createSegmentMachine(sequence());
  m.startTake();
  m.next(3);
  feed(m, 50, 1);
  assert.equal(seconds(m.acceptedSeconds('A')), 1);
  assert.equal(m.acceptedSeconds('B'), 0);
});

test('a 2.99–3.01 straddle is excluded and 1.98 accepted seconds does not meet steady', () => {
  const m = createSegmentMachine(sequence('steady'));
  m.startTake(1);
  m.next(3);
  feed(m, 99, 1);
  m.onFrame(frame(2.99), score, true);
  assert.equal(m.excludedFrames(), 1);
  assert.equal(seconds(m.acceptedSeconds('A')), 1.98);
  assert.equal(m.acceptedSeconds('B'), 0);
  assert.equal(m.current().id, 'B');
  const run = createSegmentMachine(sequence('steady'));
  run.startTake();
  feed(run, 99);
  assert.equal(run.current().id, 'A');
  assert.equal(seconds(run.steadySeconds()), 1.98);
});

test('feedback boundaries use caller capture time and resolve forced and saved modes', () => {
  const seq = sequence();
  seq.segments[1].feedback = 'hidden';
  seq.segments[2].feedback = 'shown';
  const m = createSegmentMachine(seq, { savedMode: 'glance' });
  m.startTake();
  m.setFeedback('blind', 3);
  m.next(4);
  m.setFeedback('glance', 4.5);
  m.next(5);
  m.onTakeEnd(6, true);
  assert.deepEqual(
    m.intervals().map((r) => [r.segment_id, r.start_s, r.end_s, r.mode]),
    [
      ['A', 0, 3, 'glance'],
      ['A', 3, 4, 'blind'],
      ['B', 4, 5, 'blind'],
      ['C', 5, 6, 'guide'],
    ]
  );
  assert.equal(m.attribute(frame(3))?.mode, 'blind');
});

test('late steady completion splits feedback history at capture 2 without resetting the run', () => {
  const seq = sequence('steady');
  seq.segments[1].feedback = 'hidden';
  const m = createSegmentMachine(seq);
  m.startTake();
  feed(m, 75);
  m.setFeedback('glance', 3);
  feed(m, 25, 1.5);
  assert.equal(m.current().id, 'B');
  assert.deepEqual(
    m.intervals().map((r) => [r.segment_id, r.start_s, r.end_s, r.mode]),
    [
      ['A', 0, 2, 'guide'],
      ['B', 2, null, 'blind'],
    ]
  );
  feed(m, 50, 2);
  assert.equal(seconds(m.acceptedSeconds('A')), 2);
  assert.equal(seconds(m.acceptedSeconds('B')), 1);
});

test('late steady completion preserves a preference change hidden by shown feedback', () => {
  const seq = sequence('manual', {
    segments: [
      { id: 'A', advance: 'steady', feedback: 'shown' },
      { id: 'B', advance: 'manual', feedback: 'default' },
    ],
  });
  const m = createSegmentMachine(seq, { savedMode: 'guide' });
  m.startTake();
  feed(m, 75);
  m.setFeedback('glance', 3);
  feed(m, 25, 1.5);
  assert.deepEqual(m.intervals(), [
    { sequence_id: 'seq', segment_id: 'A', start_s: 0, end_s: 2, mode: 'guide' },
    { sequence_id: 'seq', segment_id: 'B', start_s: 2, end_s: 3, mode: 'guide' },
    { sequence_id: 'seq', segment_id: 'B', start_s: 3, end_s: null, mode: 'glance' },
  ]);
});

test('late steady completion merges adjacent forced blind exposures', () => {
  const seq = sequence('manual', {
    segments: [
      { id: 'A', advance: 'steady', feedback: 'default' },
      { id: 'B', advance: 'manual', feedback: 'hidden' },
    ],
  });
  const m = createSegmentMachine(seq, { savedMode: 'guide' });
  m.startTake();
  feed(m, 75);
  m.setFeedback('glance', 3);
  feed(m, 25, 1.5);
  assert.deepEqual(m.intervals(), [
    { sequence_id: 'seq', segment_id: 'A', start_s: 0, end_s: 2, mode: 'guide' },
    { sequence_id: 'seq', segment_id: 'B', start_s: 2, end_s: null, mode: 'blind' },
  ]);
});

test('querying a straddling frame leaves exclusion counting to ingestion', () => {
  const m = createSegmentMachine(sequence());
  m.startTake();
  m.next(3);
  assert.equal(m.attribute(frame(2.99)), null);
  assert.equal(m.excludedFrames(), 0);
  m.onFrame(frame(2.99), score, true);
  assert.equal(m.excludedFrames(), 1);
  assert.equal(m.attribute(frame(2.99)), null);
  assert.equal(m.excludedFrames(), 1);
});

test('a move at a feedback interval start replaces that interval', () => {
  const m = createSegmentMachine(sequence());
  m.startTake();
  m.setFeedback('blind', 3);
  m.next(3);
  assert.deepEqual(m.intervals(), [
    { sequence_id: 'seq', segment_id: 'A', start_s: 0, end_s: 3, mode: 'guide' },
    { sequence_id: 'seq', segment_id: 'B', start_s: 3, end_s: null, mode: 'blind' },
  ]);
  m.previous(3);
  assert.deepEqual(m.intervals(), [
    { sequence_id: 'seq', segment_id: 'A', start_s: 0, end_s: 3, mode: 'guide' },
    { sequence_id: 'seq', segment_id: 'A', start_s: 3, end_s: null, mode: 'blind' },
  ]);
});

test('loop insertion excludes the already-credited frame crossing capture 1.01', () => {
  const seq = sequence('loop');
  seq.segments = [seq.segments[0], seq.segments[1]];
  const m = createSegmentMachine(seq, { duration_s: 1.01 });
  m.startTake();
  m.onFrame(frame(1), score, true);
  assert.equal(m.acceptedSeconds('A'), 0.02);
  m.onFrame(frame(1.02), score, true);
  assert.equal(m.acceptedSeconds('A'), 0);
  assert.equal(m.acceptedSeconds('B'), 0.02);
  assert.equal(m.excludedFrames(), 1);
  assert.deepEqual(
    m.intervals().map((r) => [r.segment_id, r.start_s, r.end_s]),
    [
      ['A', 0, 1.01],
      ['B', 1.01, null],
    ]
  );
});

test('a retroactive boundary reassigns whole frames and excludes straddling frames', () => {
  const m = createSegmentMachine(sequence());
  m.startTake();
  m.onFrame(frame(2.99), score, true);
  m.onFrame(frame(3.02), score, true);
  assert.equal(m.acceptedSeconds('A'), 0.04);
  m.next(3);
  assert.equal(m.acceptedSeconds('A'), 0);
  assert.equal(m.acceptedSeconds('B'), 0.02);
  assert.equal(m.excludedFrames(), 1);
});

test('a steady sequence keeps the segment the take reached and idle moves pick the next take start', () => {
  const m = createSegmentMachine(sequence('steady'));
  m.startTake();
  feed(m, 200);
  assert.equal(m.current().id, 'C');
  m.onTakeEnd(4, true);
  m.startTake();
  assert.equal(m.current().id, 'C');
  assert.equal(m.intervals()[0].segment_id, 'C');
  m.onTakeEnd(1, true);
  m.previous(1);
  m.startTake();
  assert.equal(m.current().id, 'B');
  assert.equal(m.intervals()[0].segment_id, 'B');
});

test('a manual daily sequence keeps its cursor across takes and days within a visit', () => {
  let date = new Date(1970, 0, 2, 12);
  const m = createSegmentMachine(sequence('manual', { end: 'wrap', start: 'daily' }), {
    now: () => date,
  });
  m.startTake();
  m.next(1);
  assert.equal(m.current().id, 'C');
  m.onTakeEnd(2, true);
  m.startTake();
  assert.equal(m.current().id, 'C');
  date = new Date(1970, 0, 3, 12);
  m.onTakeEnd(2, true);
  m.startTake();
  assert.equal(m.current().id, 'C');
});

for (const [end, expected] of [
  ['stop', 'B'],
  ['wrap', 'A'],
] as const) {
  test(`a shorter same-ID sequence normalizes its retained ${end} cursor`, () => {
    const cursors = new Map<string, number>();
    const seq = sequence('manual', { end });
    const old = createSegmentMachine(seq, { cursors });
    old.next(0);
    old.next(0);
    const m = createSegmentMachine(
      { ...seq, segments: [seq.segments[0], seq.segments[1]] },
      { cursors }
    );
    assert.equal(m.current().id, expected);
    m.startTake();
    assert.equal(m.intervals()[0].segment_id, expected);
  });
}

test('a move stamped before the last boundary lands on that boundary', () => {
  const m = createSegmentMachine(sequence());
  m.startTake();
  m.next(3);
  m.next(2.5);
  assert.deepEqual(
    m.intervals().map((row) => [row.segment_id, row.start_s, row.end_s]),
    [
      ['A', 0, 3],
      ['C', 3, null],
    ]
  );
  feed(m, 50, 3);
  assert.equal(seconds(m.acceptedSeconds('C')), 1);
});

test('a move before the first interval changes its segment without moving its start', () => {
  const m = createSegmentMachine(sequence());
  m.startTake(2);
  m.next(1);
  assert.equal(m.current().id, 'B');
  assert.deepEqual(m.intervals(), [
    { sequence_id: 'seq', segment_id: 'B', start_s: 2, end_s: null, mode: 'guide' },
  ]);
});

test('Guide to Glance during a hidden segment keeps one blind interval', () => {
  const seq = sequence();
  seq.segments[0].feedback = 'hidden';
  const m = createSegmentMachine(seq, { savedMode: 'guide' });
  m.startTake();
  m.setFeedback('glance', 1);
  assert.deepEqual(m.intervals(), [
    { sequence_id: 'seq', segment_id: 'A', start_s: 0, end_s: null, mode: 'blind' },
  ]);
  m.next(2);
  assert.equal(m.intervals()[1].mode, 'glance');
});

test('feedback at the open interval start replaces its mode', () => {
  const m = createSegmentMachine(sequence());
  m.startTake();
  m.next(3);
  m.setFeedback('blind', 3);
  assert.deepEqual(m.intervals(), [
    { sequence_id: 'seq', segment_id: 'A', start_s: 0, end_s: 3, mode: 'guide' },
    { sequence_id: 'seq', segment_id: 'B', start_s: 3, end_s: null, mode: 'blind' },
  ]);
});

test('shared feedback resolution honors forced modes and stage-resolved input', () => {
  assert.equal(resolveFeedbackMode('glance', null, 'blind'), 'blind');
  assert.equal(resolveFeedbackMode('blind', null, 'guide'), 'guide');
  assert.equal(resolveFeedbackMode('glance', null, null), 'glance');
  assert.equal(resolveFeedbackMode('guide', 'carryover'), 'blind');
  const seq = sequence();
  seq.segments[1].feedback = 'shown';
  seq.segments[2].feedback = 'hidden';
  const m = createSegmentMachine(seq, { savedMode: 'blind' });
  m.startTake();
  m.next(1);
  m.next(2);
  assert.deepEqual(
    m.intervals().map((r) => r.mode),
    ['blind', 'guide', 'blind']
  );
});

test('empty sequences are rejected at construction', () => {
  const seq = sequence();
  seq.segments.splice(0);
  assert.throws(() => createSegmentMachine(seq), /segments must not be empty/);
});

test('loop sequences require a duration at construction', () => {
  assert.throws(() => createSegmentMachine(sequence('loop')), /loop requires duration_s/);
});

test('previous at the first segment of a stop sequence leaves the interval intact', () => {
  const m = createSegmentMachine(sequence());
  m.startTake();
  assert.equal(m.previous(1), false);
  assert.equal(m.current().id, 'A');
  assert.deepEqual(m.intervals(), [
    { sequence_id: 'seq', segment_id: 'A', start_s: 0, end_s: null, mode: 'guide' },
  ]);
});
