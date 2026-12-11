// Saving the person's words through the acoustic worker: the scheduler's edit-transcript request,
// an analysis that carries the edited words, and the worker's call to the Python edit entry.
import assert from 'node:assert/strict';
import test from 'node:test';
import type { WorkerEvent } from '../../web/app/application/worker-protocol';
import { flush, report, runBundledWorker, setup, task } from './browser-worker-fixture';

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
  const { request, bytes } = workers[0].messages[0];
  assert.equal(request.type, 'edit-transcript');
  assert.deepEqual(request.previous, edited);
  assert.deepEqual(request.result, report);
  assert.deepEqual(request.words, words);
  assert.equal(bytes, undefined);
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
  const sent = workers[0].messages[0].request;
  assert.equal(sent.type, 'analyze');
  assert.deepEqual(sent.editedTranscript, edited);
  workers[0].event({ type: 'result', result: report, artifacts: [], heapBytes });
  await analysis;
  await flush();
  assert.equal('editedTranscript' in workers[0].messages[1].request, false);
  workers[0].event({ type: 'result', result: report, artifacts: [], heapBytes });
  await plain;
  runtime.dispose();
});

test('the worker saves words with the Python edit entry and answers a refused edit with its error', async () => {
  const events: WorkerEvent[] = [];
  const globals = new Map<string, unknown>();
  const calls: Array<{ code: string; input: unknown }> = [];
  const answers = [
    JSON.stringify(edited),
    JSON.stringify({
      error: { code: 'validation_failed', message: 'This recording has no transcript to edit.' },
    }),
  ];
  const dispatch = await runBundledWorker({
    ArrayBuffer,
    Uint8Array,
    URL,
    crypto,
    TextEncoder,
    TextDecoder,
    testPython: {
      FS: {},
      globals,
      _module: { HEAP8: { length: heapBytes } },
      runPythonAsync: async (code: string) => {
        if (code.includes('gc.collect')) return undefined;
        calls.push({ code, input: JSON.parse(globals.get('_browser_input') as string) });
        return answers.shift();
      },
    },
    postMessage: (event) => events.push(event),
  });
  const words = [{ text: 'hi', start: 0, end: 0.8 }];
  const send = (id: string) =>
    dispatch({
      request: {
        version: 1,
        requestId: id,
        jobId: id,
        generation: 0,
        type: 'edit-transcript',
        previous: null,
        result: report,
        words,
      },
      manifestUrl: 'https://example.test/runtime.json',
    });
  send('save');
  await flush();
  send('refused');
  await flush();

  assert.match(calls[0].code, /from browser_entry import edit_transcript_json/);
  assert.deepEqual(calls[0].input, { previous: null, result: report, words });
  const terminals = events.filter((event) => event.type !== 'ready' && event.type !== 'progress');
  assert.deepEqual(
    terminals.map((event) => [event.requestId, event.type]),
    [
      ['save', 'edit-transcript-result'],
      ['refused', 'error'],
    ]
  );
  const refused = terminals[1];
  assert.equal(refused.type, 'error');
  assert.deepEqual(
    { ...refused.error },
    { code: 'validation_failed', message: 'This recording has no transcript to edit.' }
  );
  assert.equal(globals.size, 0);
});
