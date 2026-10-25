import assert from 'node:assert/strict';
import test from 'node:test';
import { comparableContexts, createTakeContext } from '../../web/app/practice/take-context';
import { practiceRecord } from '../../web/app/application/take-records';
import definition from '../fixtures/web/digest_definition.json';
import { recordingFile } from '../../web/app/application/wav';
import { context, storage } from './take-context-fixture';

test('comparison uses exposure, definition, supplied text and goal identity, ignoring durations', () => {
  const first = context(), second = context();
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

test('free practice starts a UUID context without an exercise or score method', async () => {
  const ctx = await createTakeContext(null, null, {targets: {}, target_directions: {}}, 'custom_tracking_only', 'blind', null, null);
  assert.match(ctx.record_id, /^[\da-f]{8}-[\da-f]{4}-4[\da-f]{3}-[89ab][\da-f]{3}-[\da-f]{12}$/);
  assert.match(ctx.started_at, /Z$/);
  assert.equal(ctx.exercise, null);
  assert.equal(ctx.score_method, null);
  assert.equal(ctx.target.goal_low_hz, null);
  assert.equal(ctx.feedback.saved_mode, 'blind');
});

test('a served separation policy is copied into the score method and splits comparisons', async () => {
  const narrow = { id: 'pitch-stair', schema_version: 'exercise-definition-v2', title: 'Pitch Stair', kind: 'pitch_stair',
    metric: 'pitch_hz', duration_s: 10, tolerance: 16, tolerance_unit: 'hz', summary: '', cue: '', stage_kind: 'drill',
    targets: [{time_s: 0, value: 168}, {time_s: 5, value: 192}], separation_policy: 'unscored-narrow-span' } as const;
  const targets = {targets: {}, target_directions: {}};
  const unscored = await createTakeContext(narrow, null, targets, null, 'guide', null, null);
  const scored = await createTakeContext({...narrow, separation_policy: 'scored'}, null, targets, null, 'guide', null, null);
  const { separation_policy: _served, ...legacy } = narrow;
  const before = await createTakeContext(legacy, null, targets, null, 'guide', null, null);
  assert.equal(unscored.score_method!.separation_policy, 'unscored-narrow-span');
  assert.equal(scored.score_method!.separation_policy, 'scored');
  assert.equal(before.score_method!.separation_policy, null);
  // The three contexts share one definition digest, so only score_method.separation_policy splits them.
  assert.equal(unscored.exercise!.definition_digest, scored.exercise!.definition_digest);
  assert.equal(scored.exercise!.definition_digest, before.exercise!.definition_digest);
  assert.equal(comparableContexts(unscored, scored), false);
  assert.equal(comparableContexts(scored, before), false);
});

test('a served separation policy leaves the definition digest at its pre-policy value', async () => {
  const served = { ...definition, separation_policy: null } as unknown as Parameters<typeof createTakeContext>[0];

  const ctx = await createTakeContext(served, null, {targets: {}, target_directions: {}}, null, 'guide', null, null);

  // The digest the fixture had before exercise libraries served a separation policy.
  assert.equal(ctx.exercise!.definition_digest, '022bc25f298329b5');
});

test('lost finalization response and concurrent retries reuse one browser analysis identity', async t => {
  const {store, app} = await storage(t);
  const file = recordingFile([new ArrayBuffer(48000)], 24000, 8000, 'take.wav');
  await app.finalizeRecording(file, {}, 'hold', 'Take label', '5a1e7a6e-0000-4000-8000-000000000001');
  await Promise.all([app.finalizeRecording(file, {}, 'hold', 'Take label', '5a1e7a6e-0000-4000-8000-000000000001'), app.finalizeRecording(file, {}, 'hold', 'Take label', '5a1e7a6e-0000-4000-8000-000000000001')]);
  const jobs = await store.listJobs();
  assert.equal(jobs.length, 1); assert.equal(jobs[0].label, 'Take label'); assert.equal(jobs[0].input!.record_id, '5a1e7a6e-0000-4000-8000-000000000001');
});

for (const record_id of [null, 'different-take']) test(`link repair refuses an analysis tagged ${record_id}`, async t => {
  const {store, app} = await storage(t);
  await app.createPracticeRecord(practiceRecord(context(), 3, {session_id: 'deleted'}));
  await store.createJob({id: 'other-analysis', status: 'held', input: {record_id}}, new Blob(['audio']),
    {settings: {}, config: {}, profile: {}, runtime: {id: 'test', version: '1'}, models: []});
  await assert.rejects(app.createPracticeRecord(practiceRecord(context(), 3, {session_id: 'other-analysis'})), {status: 409});
  const rows = await store.listPracticeRecords();
  assert.equal(rows.length, 1);
  assert.equal(rows[0].session_id, 'deleted'); assert.equal(rows[0].duration_seconds, 3);
});

test('a retry carrying a different take under the stored id is refused even with a repairable link', async t => {
  const {store, app} = await storage(t);
  await app.createPracticeRecord(practiceRecord(context(), 3, {session_id: 'deleted', self_rating: 4}));
  await store.createJob({id: 'replacement', status: 'held', input: {record_id: '0f6c7e2a-3b1d-4c5e-9a8b-7d6e5f4a3b2c'}}, new Blob(['audio']),
    {settings: {}, config: {}, profile: {}, runtime: {id: 'test', version: '1'}, models: []});
  await assert.rejects(app.createPracticeRecord(practiceRecord(context(), 9, {session_id: 'replacement', self_rating: 4})), {status: 409});
  const rows = await store.listPracticeRecords();
  assert.equal(rows.length, 1);
  assert.equal(rows[0].session_id, 'deleted'); assert.equal(rows[0].duration_seconds, 3);
});

test('a practice record whose context names another record, or that names none, is refused', async t => {
  const {store, app} = await storage(t);
  await assert.rejects(app.createPracticeRecord({...practiceRecord(context(), 3), record_id: '9b8a7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d'}),
    {code: 'CONTRACT_INVALID', status: 422});
  const {record_id: _, ...unnamed} = practiceRecord(context(), 3);
  await assert.rejects(app.createPracticeRecord(unnamed as never), {code: 'CONTRACT_INVALID'});
  assert.deepEqual(await store.listPracticeRecords(), []);
});

for (const recordId of ['0123456789ab', 'Same-Take', '00000000-0000-4000-8000-00000000000A']) test(`an analysis held under record id ${recordId} is refused before it is stored`, async t => {
  const {store, app} = await storage(t);
  const file = recordingFile([new ArrayBuffer(48000)], 24000, 8000, 'take.wav');
  await assert.rejects(app.finalizeRecording(file, {}, 'hold', 'Take label', recordId), {code: 'CONTRACT_INVALID'});
  assert.deepEqual(await store.listJobs(), []);
});
