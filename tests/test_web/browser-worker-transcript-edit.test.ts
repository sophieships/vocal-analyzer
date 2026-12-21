// Saving the person's words through the acoustic worker: the scheduler's edit-transcript request,
// an analysis that carries the edited words, and word timing without Python.
import assert from 'node:assert/strict';
import test from 'node:test';
import { flush, report, runBundledWorker, setup, task } from './browser-worker-fixture';

/** The fields these tests read from a worker event. */
type Posted = {
  type: string;
  requestId: string;
  error?: object;
  result?: { edited_at: string };
};

/** WebAssembly memory after an operation. */
const heapBytes = 286e6;

/** An edited transcript as the Python rule stores it. */
const edited = {
  schema: 1,
  edited_at: '2026-11-01T10:00:00+00:00',
  consumed_by: null,
  whisper_words: [{ text: 'hello', start: 0, end: 0.8 }],
  words: [{ text: 'hi', start: 0, end: 0.8, changed: true }],
};

test('saving words sends the stored edit, the report and the words, and accepts only an edit result', async () => {
  const { runtime, workers } = setup();
  const words = [{ text: 'hi' }, { text: 'there', start: 0.8, end: 1.2 }];
  const saved = runtime.editTranscript({
    previous: edited as never,
    result: report as never,
    words,
  });
  await flush();
  const { request, audio } = workers[0].messages[0];
  assert.equal(request.type, 'edit-transcript');
  assert.deepEqual(request.previous, edited);
  assert.deepEqual(request.result, report);
  assert.deepEqual(request.words, words);
  assert.equal(audio, undefined);
  workers[0].event({ type: 'edit-transcript-result', result: edited, heapBytes });
  await saved;
  const mismatched = runtime.editTranscript({ previous: null, result: null, words });
  await flush();
  workers[0].event({ type: 'result', result: report, artifacts: [], heapBytes });
  await assert.rejects(mismatched, { code: 'CONTRACT_INVALID' });
  runtime.dispose();
});

test("an analysis with the person's words carries their edited transcript to the worker", async () => {
  const { runtime, workers } = setup();
  const analysis = runtime.analyze({ ...task('rerun'), editedTranscript: edited as never });
  const plain = runtime.analyze(task('plain'));
  await flush();
  assert.deepEqual(workers[0].messages[0].request.editedTranscript, edited);
  workers[0].event({ type: 'result', result: report, artifacts: [], heapBytes });
  await analysis;
  await flush();
  assert.equal('editedTranscript' in workers[0].messages[1].request, false);
  workers[0].event({ type: 'result', result: report, artifacts: [], heapBytes });
  await plain;
  runtime.dispose();
});

test('the worker times and rejects edits without an analyzer manifest or runtime', async () => {
  const events: Posted[] = [];
  const dispatch = await runBundledWorker({
    ArrayBuffer,
    Uint8Array,
    URL,
    crypto,
    TextEncoder,
    TextDecoder,
    get testPython() {
      return assert.fail('unexpected analyzer load');
    },
    postMessage: (event: unknown) => events.push(event as Posted),
  });
  const words = [{ text: 'hi' }];
  const send = (id: string) =>
    dispatch({
      data: {
        request: {
          version: 2,
          requestId: id,
          jobId: id,
          generation: 0,
          type: 'edit-transcript',
          previous: id === 'save' ? edited : null,
          result: null,
          words,
        },
      },
    });
  send('save');
  await flush();
  send('refused');
  await flush();

  const terminals = events.filter((event) => event.type !== 'ready' && event.type !== 'progress');
  assert.deepEqual(
    terminals.map((event) => [event.requestId, event.type]),
    [
      ['save', 'edit-transcript-result'],
      ['refused', 'error'],
    ]
  );
  assert.deepEqual(
    { ...terminals[1].error },
    { code: 'validation_failed', message: 'This recording has no transcript to edit.' }
  );
  const value = structuredClone(terminals[0].result);
  assert.ok(value);
  assert.ok(Number.isFinite(Date.parse(value.edited_at)));
  assert.deepEqual(value, { ...edited, edited_at: value.edited_at });
});
