import assert from 'node:assert/strict';
import test from 'node:test';
import { IDBObjectStore, IDBKeyRange } from 'fake-indexeddb';
import { memoryLocks } from './web-locks-fixture.ts';
import { openTakeLog } from '../../web/app/storage/takes.ts';
import { drain, plain, deferred, boot, storedTake } from './practice-registry-fixture.mjs';

test('Start persists context before packets; Next, feedback and Finish persist capture-clock boundaries and freeze library and goals', async (t) => {
  const c = await boot(t);
  await c.activate();
  await c.pick('phrase-read');
  const state = c.hooks.state;
  state.libraryProfile.pitch_anchor_hz = 180;
  state.libraryProfile.pitch_anchor_source = 'saved';
  state.exercisesById['phrase-read'].sequences = [
    {
      id: 'chain-oo-2',
      title: 'Sequence',
      start: 'first',
      end: 'finish',
      segments: ['one', 'two', 'three', 'four', 'five'].map((id) => ({
        id,
        advance: 'manual',
        feedback: 'default',
      })),
    },
  ];
  state.segmentCursors.set('chain-oo-2', 3);
  const pending = deferred();
  c.M.application.getExercises = () => pending.promise;
  const reload = c.hooks.reloadExercisesAfterTake(true);
  await c.start();
  const client = c.clients.at(-1),
    id = state.take.record_id;
  assert.equal(client.storedAtStart.sampleCount, 0);
  assert.equal(client.storedAtStart.context.target.anchor_hz, 180);
  assert.equal(client.storedAtStart.context.target.anchor_source, 'saved');
  assert.equal(client.storedAtStart.context.target.goal_low_hz, 165);
  assert.equal(client.storedAtStart.context.target.goal_high_hz, 255);
  assert.equal(client.storedAtStart.context.supplied.start_segment_id, 'four');
  const { chain_vowel, chain_index, chain_step } = client.storedAtStart.context.supplied;
  assert.deepEqual([chain_vowel, chain_index, chain_step], ['oo', 2, 4]);
  assert.equal(client.storedAtStart.context.feedback.intervals[0].end_s, null);
  const changed = plain(c.bodies.exercises);
  changed.items.find((ex) => ex.id === 'phrase-read').targets = [
    { time_s: 0, value: 300 },
    { time_s: 9, value: 320 },
  ];
  pending.resolve(changed);
  await reload;
  state.target = { low: 200, high: 260 };
  await c.M.prefs.patch({ surface_display: { practice: { feedback_mode: 'blind' } } });
  assert.equal(state.take.target.goal_low_hz, 165);
  assert.equal(state.take.target.goal_high_hz, 255);
  assert.equal(state.takeDefinition.targets[0].value, 180);
  assert.equal(client.options.config.exercise.targets[0].value, 180);
  c.clock.capture = 3;
  c.hooks.segmentAction('next');
  await drain();
  let row = await storedTake(c.window, id);
  assert.equal(row.context.feedback.intervals[0].end_s, 3);
  assert.equal(row.context.feedback.intervals[1].segment_id, 'five');
  client.cb.onPacket({
    frame: { timestamp_s: 2.99, duration_s: 0.02, voiced: true, f0_hz: 190, rms_dbfs: -20 },
  });
  c.clock.capture = 4;
  await c.click(c.hooks.ui.feedbackButtons.blind);
  row = await storedTake(c.window, id);
  assert.equal(row.context.feedback.intervals[1].end_s, 4);
  assert.equal(row.context.feedback.intervals[2].mode, 'blind');
  c.clock.capture = 5;
  c.hooks.segmentAction('finish');
  await drain();
  row = await storedTake(c.window, id);
  assert.equal(row.context.sequence_outcome, 'complete');
  assert.equal(row.context.feedback.intervals[2].end_s, 5);
  assert.equal(row.context.feedback.excluded_frames, 1);
  await c.stop('held');
  await c.discard();
  await c.start();
  assert.equal(state.take.target.goal_low_hz, 200);
  assert.equal(state.takeDefinition.targets[0].value, 300);
  await c.stop('second');
  await c.discard();
});

// An exercise without a sequence (sovte-warmup in the fixture library, like Constant pitch) and free
// practice record their exposure on one implicit segment that covers the take.
test('a take without a sequence started in Guide and changed to Blind at 4.0 s stores both intervals', async (t) => {
  const c = await boot(t);
  await c.activate();
  await c.pick('sovte-warmup');
  await c.start();
  const client = c.clients.at(-1),
    id = c.hooks.state.take.record_id;
  assert.deepEqual(plain(client.storedAtStart.context.feedback.intervals), [
    { sequence_id: 'take', segment_id: 'take', start_s: 0, end_s: null, mode: 'guide' },
  ]);
  c.clock.capture = 4;
  await c.click(c.hooks.ui.feedbackButtons.blind);
  let row = await storedTake(c.window, id);
  assert.deepEqual(plain(row.context.feedback.intervals), [
    { sequence_id: 'take', segment_id: 'take', start_s: 0, end_s: 4, mode: 'guide' },
    { sequence_id: 'take', segment_id: 'take', start_s: 4, end_s: null, mode: 'blind' },
  ]);
  c.clock.capture = 6.5;
  await c.stop('changed');
  row = await storedTake(c.window, id);
  assert.deepEqual(plain(row.context.feedback.intervals), [
    { sequence_id: 'take', segment_id: 'take', start_s: 0, end_s: 4, mode: 'guide' },
    { sequence_id: 'take', segment_id: 'take', start_s: 4, end_s: 6.5, mode: 'blind' },
  ]);
  assert.equal(row.context.sequence_outcome, null);
  assert.equal(row.context.supplied.sequence_id, null);
  await c.discard();
});

test('a free-practice take with no mode change stores one interval that covers the take', async (t) => {
  const c = await boot(t);
  await c.activate();
  assert.equal(c.hooks.state.exercise, '');
  await c.start();
  const id = c.hooks.state.take.record_id;
  c.clock.capture = 3.25;
  await c.stop('free');
  const row = await storedTake(c.window, id);
  assert.equal(row.context.exercise, null);
  assert.deepEqual(plain(row.context.feedback.intervals), [
    { sequence_id: 'take', segment_id: 'take', start_s: 0, end_s: 3.25, mode: 'guide' },
  ]);
  await c.discard();
});

test('a rejected v1 start reloads the library once and reports the failure', async (t) => {
  const c = await boot(t);
  await c.activate();
  await c.pick('phrase-read');
  c.hooks.state.exercisesById['phrase-read'].schema_version = 'exercise-definition-v1';
  let reloads = 0;
  c.M.application.getExercises = async () => {
    reloads++;
    return c.bodies.exercises;
  };
  const create = c.M.realtimeClient.create;
  c.M.realtimeClient.create = (cb) => {
    const client = create(cb);
    client.start = async () => {
      throw new Error("schema_version must be 'exercise-definition-v2'");
    };
    return client;
  };
  await c.click(c.hooks.ui.transportBtn);
  await drain();
  assert.equal(reloads, 1);
  assert.equal(c.clients.length, 1);
  assert.match(c.hooks.ui.status.textContent, /schema_version must be 'exercise-definition-v2'/);
});

test('segment feedback forces the display during capture and restores the saved mode after Stop', async (t) => {
  const c = await boot(t);
  await c.activate();
  await c.pick('phrase-read');
  c.hooks.state.exercisesById['phrase-read'].sequences = [
    {
      id: 'exposure',
      title: 'Sequence',
      start: 'first',
      end: 'stop',
      segments: [
        { id: 'shown', feedback: 'shown' },
        { id: 'hidden', feedback: 'hidden' },
      ],
    },
  ];
  await c.start();
  assert.equal(c.hooks.ui.main.getAttribute('data-fb'), 'guide');
  c.clock.capture = 2;
  c.hooks.segmentAction('next');
  await drain();
  assert.equal(c.hooks.ui.main.getAttribute('data-fb'), 'blind');
  const row = await storedTake(c.window, c.hooks.state.take.record_id);
  assert.equal(row.context.feedback.intervals[1].mode, 'blind');
  await c.stop('held');
  assert.equal(c.hooks.ui.main.getAttribute('data-fb'), 'guide');
  assert.equal(c.hooks.state.lastSummary.feedbackMode, 'blind');
  await c.discard();
});

test('carryover records stage-resolved exposure and the next take starts where the manual sequence stopped', async (t) => {
  const c = await boot(t);
  await c.activate();
  await c.pick('phrase-read');
  const exercise = c.hooks.state.exercisesById['phrase-read'];
  exercise.stage_kind = 'carryover';
  exercise.sequences = [
    {
      id: 'carryover',
      title: 'Sequence',
      start: 'first',
      end: 'stop',
      supplied_group: 'text',
      segments: [
        { id: 'first', advance: 'manual', shows_supplied_text: true },
        { id: 'second', advance: 'manual', shows_supplied_text: true },
      ],
    },
  ];
  await c.start();
  assert.equal(c.clients.at(-1).storedAtStart.context.feedback.intervals[0].mode, 'blind');
  c.clock.capture = 2;
  c.hooks.segmentAction('next');
  await c.stop('carryover');
  const row = await storedTake(c.window, c.hooks.state.take.record_id);
  assert.deepEqual(plain(row.context.supplied.text_ids), ['first', 'second']);
  assert.equal(row.context.feedback.intervals[1].segment_id, 'second');
  assert.equal(row.context.feedback.intervals[1].mode, 'blind');
  await c.discard();
  await c.start();
  assert.equal(c.clients.at(-1).storedAtStart.context.supplied.start_segment_id, 'second');
  await c.stop('restarted');
  await c.discard();
});

test('hidden first segment applies immediately; Stop accepts pending frames and flush duration before closing exposure', async (t) => {
  const c = await boot(t);
  await c.activate();
  await c.pick('phrase-read');
  c.hooks.state.exercisesById['phrase-read'].sequences = [
    {
      id: 'flush',
      title: 'Flush',
      start: 'first',
      end: 'stop',
      segments: [{ id: 'hidden', feedback: 'hidden' }],
    },
  ];
  await c.start();
  c.voice();
  assert.equal(c.hooks.ui.main.getAttribute('data-fb'), 'blind');
  c.clock.capture = 2;
  await c.click(c.hooks.ui.transportBtn);
  assert.equal(c.hooks.ui.main.getAttribute('data-fb'), 'blind');
  c.clients.at(-1).cb.onPacket({
    frame: { timestamp_s: 2, duration_s: 0.02, voiced: true, f0_hz: 180, rms_dbfs: -20 },
  });
  c.clock.capture = 2.1;
  c.clients.at(-1).cb.onStopped('flush-job');
  await drain();
  const row = await storedTake(c.window, c.hooks.state.take.record_id);
  assert.equal(row.context.feedback.intervals[0].end_s, 2.1);
  assert.equal(row.context.feedback.excluded_frames, 0);
  await c.discard();
});

for (const terminal of ['reject', 'stopped', 'discarded', 'digest'])
  test(`cancel startup during ${terminal} clears its log and unlocks Start`, async (t) => {
    const c = await boot(t);
    await c.activate();
    await c.pick('phrase-read');
    let id;
    const create = c.M.realtimeClient.create;
    c.M.realtimeClient.create = (cb) => {
      const client = create(cb);
      client.start = async () => {
        id = c.hooks.state.take.record_id;
        c.hooks.state.liveTake.machine.dispatch({ type: 'leave', atMs: 0 });
        if (terminal === 'reject') throw new Error('cancelled');
        if (terminal === 'stopped') cb.onStopped('cancelled-job');
        if (terminal === 'discarded') cb.onDiscarded();
      };
      return client;
    };
    const pending = deferred();
    if (terminal === 'digest')
      t.mock.method(c.window.crypto.subtle, 'digest', () => pending.promise);
    c.hooks.ui.transportBtn.click();
    if (terminal === 'digest') {
      await drain();
      c.hooks.state.liveTake.machine.dispatch({ type: 'leave', atMs: 0 });
      pending.resolve(new ArrayBuffer(32));
    }
    await drain();
    if (id) assert.equal(await storedTake(c.window, id), undefined);
    assert.equal(c.hooks.take().kind, 'closed');
    assert.notEqual(c.hooks.ui.transportBtn.getAttribute('aria-disabled'), 'true');
    assert.equal(c.hooks.ui.transportBtn.textContent, 'Start');
  });

test('Stop waits for its final context write and reports failure while keeping audio for Save retry', async (t) => {
  const c = await boot(t);
  await c.activate();
  await c.start();
  c.voice();
  const writer = c.clients.at(-1).options.take,
    pending = deferred();
  writer.append(new ArrayBuffer(96000));
  const update = writer.update.bind(writer);
  let fail = true;
  writer.update = async (patch) => {
    if (patch.practice && fail) {
      await pending.promise;
      throw new Error('Final context write failed');
    }
    return update(patch);
  };
  await c.click(c.hooks.ui.transportBtn);
  c.clients.at(-1).cb.onStopped('durable-job');
  await drain();
  assert.equal(c.hooks.ui.main.hasAttribute('data-recap'), false);
  pending.resolve();
  await drain();
  assert.match(c.hooks.ui.status.textContent, /Final context write failed/);
  await writer.flush();
  assert.equal((await storedTake(c.window, writer.id)).sampleCount, 48000);
  fail = false;
  await c.click(c.hooks.ui.saveBtn);
  assert.deepEqual(c.submits, ['durable-job']);
  assert.equal(await storedTake(c.window, writer.id), undefined);
});

test('cancelled startup releases ownership if log deletion fails without a recap', async (t) => {
  const locks = memoryLocks(),
    c = await boot(t, locks);
  await c.activate();
  let writer;
  const create = c.M.realtimeClient.create;
  c.M.realtimeClient.create = (cb) => {
    const client = create(cb);
    client.start = async (options) => {
      writer = options.take;
      c.hooks.state.liveTake.machine.dispatch({ type: 'leave', atMs: 0 });
      throw new Error('cancelled');
    };
    return client;
  };
  const del = IDBObjectStore.prototype.delete;
  t.mock.method(IDBObjectStore.prototype, 'delete', function (...args) {
    if (this.name === 'chunks') throw new Error('delete failed');
    return del.apply(this, args);
  });
  await c.click(c.hooks.ui.transportBtn);
  Object.assign(globalThis, { IDBKeyRange });
  const log = await openTakeLog({ indexedDB: c.window.indexedDB, locks });
  const visible = (await log.list()).length;
  await writer.close();
  log.close();
  assert.equal(!!c.hooks.state.lastSummary, false);
  assert.equal(c.hooks.take().kind, 'closed');
  assert.equal(visible, 1);
});

test('a feedback change while the take starts is recorded in its exposure', async (t) => {
  const c = await boot(t);
  await c.activate();
  await c.pick('phrase-read');
  c.hooks.state.exercisesById['phrase-read'].sequences = [
    {
      id: 'seq',
      title: 'Sequence',
      start: 'first',
      end: 'stop',
      segments: [{ id: 'one', advance: 'manual', feedback: 'default' }],
    },
  ];
  await c.click(c.hooks.ui.transportBtn);
  assert.equal(c.hooks.take().kind, 'starting');
  await c.click(c.hooks.ui.feedbackButtons.blind);
  c.clients.at(-1).cb.onStarted({});
  await drain();
  c.clock.capture = 3;
  await c.stop('held');
  const row = await storedTake(c.window, c.hooks.state.take.record_id);
  assert.deepEqual(
    row.context.feedback.intervals.map((i) => [i.segment_id, i.mode, i.start_s, i.end_s]),
    [['one', 'blind', 0, 3]]
  );
  assert.equal(row.practice.feedback_mode, 'blind');
  await c.discard();
});
