import assert from 'node:assert/strict';
import test from 'node:test';
import { savedAnalysis } from '../../web/app/worker/saved-analysis';
import { instantiate, request, speech } from './browser-saved-fixture';

async function analyze(samples: Float32Array, checkpoint?: Blob) {
  const saved: Blob[] = [];
  const messages: string[] = [];
  const { report } = await savedAnalysis(
    request('take'),
    { samples, sampleRate: 16000 },
    instantiate,
    (message) => messages.push(message),
    checkpoint,
    async (blob) => void saved.push(blob)
  );
  const { timestamp: _, ...analysis } = report.analysis;
  return { report: { ...report, analysis }, saved, first: messages[0] };
}

test('an unreadable checkpoint is measured again from the audio and a valid one is reused', async () => {
  const samples = (await speech()).slice(0, 24000);
  const fresh = await analyze(samples);
  assert.equal(fresh.first, 'Measuring pitch');
  const [valid] = fresh.saved;

  const reused = await analyze(samples, valid);
  assert.equal(reused.first, 'Restoring pitch and formants');
  assert.deepEqual(reused.saved, []);
  assert.deepEqual(reused.report, fresh.report);

  const length = new Uint32Array(await valid.slice(0, 4).arrayBuffer())[0];
  const header = JSON.parse(await valid.slice(4, 4 + length).text());
  const data = valid.slice(4 + length);
  const encode = (text: string, tracks = data) => {
    const bytes = new TextEncoder().encode(text);
    return new Blob([new Uint32Array([bytes.length]), bytes, tracks]);
  };
  const withHeader = (changes: object) => encode(JSON.stringify({ ...header, ...changes }));
  const trackBytes = 2 * 8 * header.count;
  const broken: Record<string, Blob> = {
    empty: new Blob([]),
    'truncated length': valid.slice(0, 2),
    'truncated header': valid.slice(0, 40),
    'bad JSON': encode('{'),
    'null header': encode('null'),
    'missing count': withHeader({ count: undefined }),
    'negative count': withHeader({ count: -1 }),
    'zero count': withHeader({ count: 0 }),
    'fractional count': withHeader({ count: 1.5 }),
    'null median': withHeader({ pitch: { ...header.pitch, median: null } }),
    'missing floor': withHeader({ pitch: { ...header.pitch, effective_floor_hz: undefined } }),
    'missing formant modes': withHeader({ formants: {} }),
    'partial value': valid.slice(0, valid.size - 3),
    'partial formant row': valid.slice(0, valid.size - 8),
    'short pitch track': encode(JSON.stringify(header), data.slice(0, trackBytes - 8)),
    'no formant rows': encode(JSON.stringify(header), data.slice(0, trackBytes)),
  };
  for (const [name, checkpoint] of Object.entries(broken)) {
    const again = await analyze(samples, checkpoint);
    assert.equal(again.first, 'Measuring pitch', name);
    assert.equal(again.saved.length, 1, name);
    assert.deepEqual(again.report, fresh.report, name);
  }
});
