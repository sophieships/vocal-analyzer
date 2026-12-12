import assert from 'node:assert/strict';
import test from 'node:test';
import { starterLibrary } from './browser-application-fixture';
import { validate } from '../../web/app/application/contracts';
import type {
  ExerciseDefinitionView,
  SegmentSequenceView,
  SegmentView,
} from '../../web/app/application/generated';
import { comparableContexts, createTakeContext } from '../../web/app/practice/take-context';
import { practiceRecord } from '../../web/app/application/take-records';
import definitionFixture from '../fixtures/web/digest_definition.json';
import { recordingFile } from '../../web/app/application/wav';
import { context, storage } from './take-context-fixture';

const noBands = { targets: {}, target_directions: {}, near_margins: {} };
let definition: ExerciseDefinitionView;
test.before(async () => {
  [definition] = validate('ExerciseLibrary', {
    ...(await starterLibrary()),
    items: [definitionFixture],
  }).items;
});

test('comparison uses exposure, definition, supplied text and goal identity, ignoring durations', () => {
  const first = context(),
    second = context();
  second.feedback.intervals[0].end_s = 9;
  assert.equal(comparableContexts(first, second), true);
  second.feedback.intervals[0].mode = 'blind';
  assert.equal(comparableContexts(first, second), false);
  second.feedback.intervals[0].mode = 'guide';
  second.exercise!.definition_digest = 'cccccccccccccccc';
  assert.equal(comparableContexts(first, second), false);
  second.exercise!.definition_digest = 'aaaaaaaaaaaaaaaa';
  second.supplied.text_ids = ['five'];
  assert.equal(comparableContexts(first, second), false);
  first.target.goal_fingerprint = second.target.goal_fingerprint = null;
  first.supplied.text_ids = second.supplied.text_ids = null;
  assert.equal(comparableContexts(first, second), true);
  assert.equal(comparableContexts(null, second), false);
});

test('takes without a sequence compare by their exposure intervals; older records without intervals by their saved mode', () => {
  const whole = (start_s: number, end_s: number, mode: 'guide' | 'glance' | 'blind') => ({
    sequence_id: 'take',
    segment_id: 'take',
    start_s,
    end_s,
    mode,
  });
  const free = (intervals: ReturnType<typeof whole>[], saved_mode: 'guide' | 'blind' = 'guide') => {
    const ctx = context();
    ctx.exercise = null;
    ctx.score_method = null;
    ctx.supplied.text_ids = null;
    ctx.feedback = { saved_mode, intervals, excluded_frames: 0 };
    return ctx;
  };
  const guideOnly = free([whole(0, 6, 'guide')]);
  assert.equal(comparableContexts(guideOnly, free([whole(0, 9.5, 'guide')])), true);
  assert.equal(
    comparableContexts(guideOnly, free([whole(0, 4, 'guide'), whole(4, 6, 'blind')])),
    false
  );
  // A record saved before records carried intervals has none and compares by its saved mode: with another such record,
  // and with a take that stayed in that one mode; never with a take that changed mode.
  assert.equal(comparableContexts(free([]), free([])), true);
  assert.equal(comparableContexts(free([]), free([], 'blind')), false);
  assert.equal(comparableContexts(free([]), guideOnly), true);
  assert.equal(comparableContexts(free([], 'blind'), free([whole(0, 5, 'blind')])), true);
  assert.equal(
    comparableContexts(free([]), free([whole(0, 4, 'guide'), whole(4, 6, 'blind')])),
    false
  );
  assert.equal(comparableContexts(free([], 'blind'), guideOnly), false);
});

test('free practice starts a UUID context without an exercise or score method', async () => {
  const ctx = await createTakeContext(
    null,
    null,
    noBands,
    'custom_tracking_only',
    'blind',
    null,
    null
  );
  assert.match(ctx.record_id, /^[\da-f]{8}-[\da-f]{4}-4[\da-f]{3}-[89ab][\da-f]{3}-[\da-f]{12}$/);
  assert.match(ctx.started_at, /Z$/);
  assert.equal(ctx.exercise, null);
  assert.equal(ctx.score_method, null);
  assert.equal(ctx.target.goal_low_hz, null);
  assert.equal(ctx.feedback.saved_mode, 'blind');
});

test('a served separation policy is copied into the score method and splits comparisons', async () => {
  const narrow = {
    id: 'pitch-stair',
    schema_version: 'exercise-definition-v2',
    title: 'Pitch stair',
    kind: 'pitch_stair',
    metric: 'pitch_hz',
    duration_s: 10,
    tolerance: 16,
    tolerance_unit: 'hz',
    summary: '',
    cue: '',
    stage_kind: 'drill',
    targets: [
      { time_s: 0, value: 168 },
      { time_s: 5, value: 192 },
    ],
    separation_policy: 'unscored-narrow-span',
  } satisfies ExerciseDefinitionView;
  const unscored = await createTakeContext(narrow, null, noBands, null, 'guide', null, null);
  const scored = await createTakeContext(
    { ...narrow, separation_policy: 'scored' },
    null,
    noBands,
    null,
    'guide',
    null,
    null
  );
  const { separation_policy: _served, ...legacy } = narrow;
  const before = await createTakeContext(legacy, null, noBands, null, 'guide', null, null);
  assert.equal(unscored.score_method!.separation_policy, 'unscored-narrow-span');
  assert.equal(scored.score_method!.separation_policy, 'scored');
  assert.equal(before.score_method!.separation_policy, null);
  // The three contexts share one definition digest, so only score_method.separation_policy splits them.
  assert.equal(unscored.exercise!.definition_digest, scored.exercise!.definition_digest);
  assert.equal(scored.exercise!.definition_digest, before.exercise!.definition_digest);
  assert.equal(comparableContexts(unscored, scored), false);
  assert.equal(comparableContexts(scored, before), false);
});

test('the definition digest leaves out the separation policy and display text', async () => {
  const served = { ...definition, separation_policy: null };

  const ctx = await createTakeContext(served, null, noBands, null, 'guide', null, null);

  // The fixture's digest without title, summary, cue, the sequence's title and description, or the
  // segments' titles, computed by the Python implementation.
  assert.equal(ctx.exercise!.definition_digest, '65c35d426c802733');
});

test('rewording an exercise keeps its takes comparable; changing its scoring does not', async () => {
  const take = (exercise: ExerciseDefinitionView) =>
    createTakeContext(exercise, null, noBands, null, 'guide', null, null);
  const sequence = definition.sequences?.[0];
  assert.ok(sequence);
  const [first, ...rest] = sequence.segments;
  const mapSegments = (
    edit: (segment: SegmentView) => SegmentView
  ): SegmentSequenceView['segments'] => [edit(first), ...rest.map(edit)];
  const original = await take(definition);
  const reworded = await take({
    ...definition,
    title: 'Echo',
    summary: 'Hold one note.',
    cue: 'Hold one easy note on ah.',
    sequences: [
      {
        ...sequence,
        title: 'Other lines',
        description: 'Two short lines',
        segments: mapSegments((segment) => ({ ...segment, title: 'Line' })),
      },
    ],
  });
  const wider = await take({ ...definition, tolerance: 25 });
  const later = await take({
    ...definition,
    targets: [
      { time_s: 0, value: 180 },
      { time_s: 0.25, value: 190 },
    ],
  });
  const newText = await take({
    ...definition,
    sequences: [
      {
        ...sequence,
        segments: mapSegments((segment) => ({ ...segment, text: `${segment.text} again` })),
      },
    ],
  });
  const newTask = await take({
    ...definition,
    sequences: [
      {
        ...sequence,
        segments: mapSegments((segment) => ({
          ...segment,
          instruction: 'Chant it on one note only.',
        })),
      },
    ],
  });

  assert.equal(reworded.exercise!.definition_digest, original.exercise!.definition_digest);
  assert.equal(comparableContexts(original, reworded), true);
  assert.notEqual(wider.exercise!.definition_digest, original.exercise!.definition_digest);
  assert.notEqual(later.exercise!.definition_digest, original.exercise!.definition_digest);
  assert.notEqual(newText.exercise!.definition_digest, original.exercise!.definition_digest);
  assert.notEqual(newTask.exercise!.definition_digest, original.exercise!.definition_digest);
  assert.equal(comparableContexts(original, later), false);
});

test('lost finalization response and concurrent retries reuse one browser analysis identity', async (t) => {
  const { store, app } = await storage(t);
  const file = recordingFile([new ArrayBuffer(48000)], 24000, 8000, 'take.wav');
  await app.finalizeRecording(
    file,
    {},
    'hold',
    'Take label',
    '5a1e7a6e-0000-4000-8000-000000000001'
  );
  await Promise.all([
    app.finalizeRecording(file, {}, 'hold', 'Take label', '5a1e7a6e-0000-4000-8000-000000000001'),
    app.finalizeRecording(file, {}, 'hold', 'Take label', '5a1e7a6e-0000-4000-8000-000000000001'),
  ]);
  const jobs = await store.listJobs();
  assert.equal(jobs.length, 1);
  assert.equal(jobs[0].label, 'Take label');
  assert.equal(jobs[0].input!.record_id, '5a1e7a6e-0000-4000-8000-000000000001');
});

test('a practice record whose context names another record, or that names none, is refused', async (t) => {
  const { store, app } = await storage(t);
  await assert.rejects(
    app.createPracticeRecord({
      ...practiceRecord(context(), 3),
      record_id: '9b8a7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d',
    }),
    { code: 'CONTRACT_INVALID', status: 422 }
  );
  const { record_id: _, ...unnamed } = practiceRecord(context(), 3);
  await assert.rejects(app.createPracticeRecord(unnamed as never), { code: 'CONTRACT_INVALID' });
  assert.deepEqual(await store.listPracticeRecords(), []);
});

for (const recordId of ['0123456789ab', 'Same-Take', '00000000-0000-4000-8000-00000000000A'])
  test(`an analysis held under record id ${recordId} is refused before it is stored`, async (t) => {
    const { store, app } = await storage(t);
    const file = recordingFile([new ArrayBuffer(48000)], 24000, 8000, 'take.wav');
    await assert.rejects(app.finalizeRecording(file, {}, 'hold', 'Take label', recordId), {
      code: 'CONTRACT_INVALID',
    });
    assert.deepEqual(await store.listJobs(), []);
  });
