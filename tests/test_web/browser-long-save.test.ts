import assert from 'node:assert/strict';
import test from 'node:test';
import { savedAnalysis } from '../../web/app/worker/saved-analysis';
import { reportTransport } from '../../web/app/worker/report-transport';
import { instantiate, request, speech } from './browser-saved-fixture';

for (const seconds of [300, 1800]) {
  test(`saved speech at 16 kHz finishes within the WASM heap budget (${seconds}s)`, async () => {
    const phrase = await speech();
    const samples = new Float32Array(seconds * 16000);
    for (let i = 0; i < samples.length; i += phrase.length) samples.set(phrase, i);
    const start = performance.now();
    const req = request('speech');
    const { report, heapBytes } = await savedAnalysis(
      req,
      { samples, sampleRate: 16000 },
      instantiate,
      () => {},
      undefined,
      async (data) => {
        assert.ok(data.size < 24 * 2 ** 20);
      }
    );
    const { reportBlob } = reportTransport(req.jobId, report);
    console.log({
      seconds,
      heapBytes,
      blobBytes: reportBlob?.size,
      elapsed: performance.now() - start,
    });
    assert.ok(reportBlob);
    assert.equal(report.timeline?.duration, seconds);
    assert.ok(report.analysis.voice_quality?.raw_h1_h2_db != null);
    assert.ok(heapBytes <= (seconds === 300 ? 128 : 512) * 2 ** 20);
  });
}
