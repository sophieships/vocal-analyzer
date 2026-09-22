import assert from 'node:assert/strict';
import test from 'node:test';
import { validateSpeechSamples, validateTranscription, BROWSER_ALIGNMENT_CAPABILITY } from '../../web/app/inference/transcription-contract';
import { BrowserTranscriptionCandidate } from '../../web/app/inference/transcription';

test('word intervals retain unknown confidence and distinct inference provenance', () => {
  const result = validateTranscription({ text: ' hello', language: 'en', words: [
    { text: ' hello', start: 0.1, end: 0.6, confidence: null },
  ] }, 1);
  assert.equal(result.words[0].confidence, null);
  assert.equal(result.words[0].text, 'hello');
  assert.equal(result.provenance.method, 'whisper-cpp-token-timestamps-split-on-word-v1');
  assert.equal(result.provenance.state, 'unavailable');
  assert.equal(BROWSER_ALIGNMENT_CAPABILITY.state, 'unavailable');
});

test('invalid timing and unsupported recording length refuse inference', () => {
  for (const [start, end] of [[-1, 0.3], [0.3, 0.3], [0.3, 1.1], [NaN, 0.5]]) {
    assert.throws(() => validateTranscription({ text: 'hi', language: 'en', words: [
      { text: 'hi', start, end, confidence: null },
    ] }, 1));
  }
  assert.throws(() => validateSpeechSamples(new Float32Array(480001)), RangeError);
  assert.throws(() => validateSpeechSamples(new Float32Array([NaN])), RangeError);
  assert.throws(() => validateSpeechSamples(new Float32Array([1.01])), RangeError);
});

test('cancelling synchronous worker inference terminates it and releases its package once', async () => {
  let terminated = 0;
  let releases = 0;
  class FakeWorker {
    onmessage?: (event: { data: { type: string } }) => void;
    postMessage(data: { type: string }) {
      if (data.type === 'load') queueMicrotask(() => this.onmessage?.({ data: { type: 'ready' } }));
    }
    terminate() { terminated += 1; }
  }
  const previous = globalThis.Worker;
  globalThis.Worker = FakeWorker as unknown as typeof Worker;
  try {
    const candidate = new BrowserTranscriptionCandidate({ manifestUrl: 'https://example.com/model/manifest.json',
      manifest: { schema_version: 1, kind: 'model', package_id: 'test', version: '1', versions: {},
        assets: [{ path: 'ggml-tiny.en-q5_1.bin', sha256: '0'.repeat(64), size_bytes: 0 }], required_capabilities: [] },
      readAsset: async () => new Uint8Array(), release: () => { releases += 1; } });
    await candidate.load();
    const abort = new AbortController();
    const result = candidate.transcribe(new Float32Array(16000), abort.signal);
    abort.abort();
    await assert.rejects(result, { name: 'AbortError' });
    candidate.dispose();
    assert.equal(terminated, 1);
    assert.equal(releases, 1);
    await assert.rejects(candidate.load(), /disposed/);
  } finally { globalThis.Worker = previous; }
});
