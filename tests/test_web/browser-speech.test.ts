import assert from 'node:assert/strict';
import test from 'node:test';
import {
  validateSpeechSamples,
  validateTranscription,
  BROWSER_ALIGNMENT_CAPABILITY,
  TranscriptionFailure,
} from '../../web/app/inference/transcription-contract';
import { BrowserTranscriptionCandidate } from '../../web/app/inference/transcription';
import { validate } from '../../web/app/application/contracts';

test("the candidate's words become the shared transcript with its method identity and unknown confidence", () => {
  const result = validateTranscription(
    {
      text: ' hello there',
      language: 'en',
      words: [
        { text: ' hello', start: 0.1, end: 0.6, confidence: null },
        { text: ' there', start: 0.6, end: 0.9, confidence: null },
      ],
    },
    1
  );
  assert.deepEqual(result, {
    full_text: 'hello there',
    segments: [
      { text: 'hello', start: 0.1, end: 0.6 },
      { text: 'there', start: 0.6, end: 0.9 },
    ],
    model_name: 'tiny.en-q5_1',
    backend_name: 'whisper.cpp',
    language: 'en',
    method_version: '1',
    vowel_formants: [],
    non_speech_spans: [],
  });
  assert.equal(BROWSER_ALIGNMENT_CAPABILITY.state, 'unavailable');
});

test('a candidate word without a leading space joins the word before it', () => {
  const result = validateTranscription(
    {
      text: ' P.D., was',
      language: 'en',
      words: [
        { text: ' P', start: 0.1, end: 0.3, confidence: null },
        { text: '.D.,', start: 0.3, end: 0.6, confidence: null },
        { text: ' was', start: 0.6, end: 0.9, confidence: null },
      ],
    },
    1
  );
  assert.equal(result.full_text, 'P.D., was');
  assert.deepEqual(result.segments, [
    { text: 'P', start: 0.1, end: 0.3 },
    { text: '.D.,', start: 0.3, end: 0.6, joins_previous: true },
    { text: 'was', start: 0.6, end: 0.9 },
  ]);
});

test('a transcript stored before backends recorded language and method version still validates', () => {
  const stored = {
    full_text: 'hi',
    segments: [{ text: 'hi', start: 0, end: 0.2 }],
    model_name: 'small',
    backend_name: 'faster-whisper',
    vowel_formants: [],
    non_speech_spans: [],
  };
  assert.deepEqual(validate('Transcript', stored), stored);
});

test('invalid timing and unsupported recording length refuse inference with a failure code', () => {
  for (const [start, end] of [
    [-1, 0.3],
    [0.3, 0.3],
    [0.3, 1.1],
    [NaN, 0.5],
  ]) {
    assert.throws(
      () =>
        validateTranscription(
          { text: 'hi', language: 'en', words: [{ text: 'hi', start, end, confidence: null }] },
          1
        ),
      { name: 'TranscriptionFailure', code: 'invalid_output' }
    );
  }
  // The second word starts before the first ends.
  assert.throws(
    () =>
      validateTranscription(
        {
          text: 'a b',
          language: 'en',
          words: [
            { text: 'a', start: 0.1, end: 0.5, confidence: null },
            { text: 'b', start: 0.4, end: 0.8, confidence: null },
          ],
        },
        1
      ),
    { code: 'invalid_output' }
  );
  // A confidence the runtime does not give is refused, not stored as a score.
  assert.throws(
    () =>
      validateTranscription(
        {
          text: 'hi',
          language: 'en',
          words: [{ text: 'hi', start: 0.1, end: 0.5, confidence: 0.9 }],
        },
        1
      ),
    { code: 'invalid_output' }
  );
  for (const samples of [
    new Float32Array(480001),
    new Float32Array([NaN]),
    new Float32Array([1.01]),
  ]) {
    assert.throws(() => validateSpeechSamples(samples), {
      name: 'TranscriptionFailure',
      code: 'invalid_input',
    });
  }
});

test('a worker error reaches the caller as its failure code', async () => {
  let releases = 0;
  class FailingWorker {
    onmessage?: (event: { data: unknown }) => void;
    postMessage(data: { type: string }) {
      queueMicrotask(() =>
        this.onmessage?.({
          data:
            data.type === 'load'
              ? { type: 'ready' }
              : {
                  type: 'error',
                  code: 'invalid_output',
                  message: 'Whisper timing quality gate failed.',
                },
        })
      );
    }
    terminate() {}
  }
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'Worker');
  Object.defineProperty(globalThis, 'Worker', { configurable: true, value: FailingWorker });
  try {
    const candidate = new BrowserTranscriptionCandidate({
      manifestUrl: 'https://example.com/model/manifest.json',
      manifest: {
        schema_version: 1,
        kind: 'model',
        package_id: 'test',
        version: '1',
        versions: {},
        assets: [{ path: 'ggml-tiny.en-q5_1.bin', sha256: '0'.repeat(64), size_bytes: 0 }],
        required_capabilities: [],
      },
      readAsset: async () => new Uint8Array(),
      release: () => {
        releases += 1;
      },
    });
    await candidate.load();
    const failure = await candidate
      .transcribe(new Float32Array(16000))
      .catch((error: unknown) => error);
    assert.ok(failure instanceof TranscriptionFailure);
    assert.equal(failure.code, 'invalid_output');
    assert.equal(releases, 1);
  } finally {
    if (previous) Object.defineProperty(globalThis, 'Worker', previous);
    else Reflect.deleteProperty(globalThis, 'Worker');
  }
});

test('cancelling synchronous worker inference terminates it and releases its package once', async () => {
  let terminated = 0;
  let releases = 0;
  class FakeWorker {
    onmessage?: (event: { data: { type: string } }) => void;
    postMessage(data: { type: string }) {
      if (data.type === 'load') queueMicrotask(() => this.onmessage?.({ data: { type: 'ready' } }));
    }
    terminate() {
      terminated += 1;
    }
  }
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'Worker');
  Object.defineProperty(globalThis, 'Worker', { configurable: true, value: FakeWorker });
  try {
    const candidate = new BrowserTranscriptionCandidate({
      manifestUrl: 'https://example.com/model/manifest.json',
      manifest: {
        schema_version: 1,
        kind: 'model',
        package_id: 'test',
        version: '1',
        versions: {},
        assets: [{ path: 'ggml-tiny.en-q5_1.bin', sha256: '0'.repeat(64), size_bytes: 0 }],
        required_capabilities: [],
      },
      readAsset: async () => new Uint8Array(),
      release: () => {
        releases += 1;
      },
    });
    await candidate.load();
    const abort = new AbortController();
    const result = candidate.transcribe(new Float32Array(16000), abort.signal);
    abort.abort();
    await assert.rejects(result, { name: 'AbortError' });
    candidate.dispose();
    assert.equal(terminated, 1);
    assert.equal(releases, 1);
    await assert.rejects(candidate.load(), /disposed/);
  } finally {
    if (previous) Object.defineProperty(globalThis, 'Worker', previous);
    else Reflect.deleteProperty(globalThis, 'Worker');
  }
});
