import assert from 'node:assert/strict';
import test from 'node:test';
import { jobFailure } from '../../web/app/application/job-failure';
import { savedAnalysis } from '../../web/app/worker/saved-analysis';
import { reportTransport } from '../../web/app/worker/report-transport';
import { instantiate, request, speech } from './browser-saved-fixture';

const long = process.env.VOCAL_ANALYZER_RUN_LONG_SAVE === '1';
for (const [seconds, sampleRate, budget] of [
  [10, 48000, 32],
  [300, 16000, 128],
  ...(long
    ? [
        [1800, 16000, 512],
        [300, 48000, 256],
        [1800, 48000, 512],
      ]
    : []),
]) {
  test(`saved speech at ${sampleRate} Hz stays within the heap budget (${seconds}s)`, async () => {
    const speech16 = await speech();
    const ratio = sampleRate / 16000;
    const phrase = Float32Array.from(
      { length: speech16.length * ratio },
      (_, i) => speech16[Math.floor(i / ratio)]
    );
    const samples = new Float32Array(seconds * sampleRate);
    for (let i = 0; i < samples.length; i += phrase.length) samples.set(phrase, i);
    const start = performance.now();
    const req = request('speech');
    const { report, heapBytes } = await savedAnalysis(
      req,
      { samples, sampleRate },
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
      sampleRate,
      peakRssBytes: process.resourceUsage().maxRSS * 1024,
      heapBytes,
      blobBytes: reportBlob?.size,
      elapsed: performance.now() - start,
    });
    assert.ok(reportBlob);
    assert.equal(report.timeline?.duration, seconds);
    assert.ok(report.analysis.voice_quality?.raw_h1_h2_db != null);
    assert.ok(heapBytes <= budget * 2 ** 20);
  });
}

test('a failed memory growth during preprocessing reports a resource limit', async () => {
  const { mappedError } = await import('../../web/app/worker/errors');
  const pcm = { samples: await speech(), sampleRate: 16000 };
  const core = await instantiate();
  for (const error of [
    new RangeError('Cannot allocate CPPS input.'),
    new RangeError('Insufficient memory for saved analysis'),
    new WebAssembly.RuntimeError('out of memory'),
    new Error('allocation failed'),
  ]) {
    core.preprocessSavedAudio = () => {
      throw error;
    };
    await assert.rejects(
      savedAnalysis(
        request('cap'),
        pcm,
        async () => core,
        () => {}
      ),
      (err) => {
        const failure = mappedError(err);
        assert.equal(failure.code, 'RESOURCE_EXHAUSTED');
        const advice = jobFailure(failure);
        assert.match(advice.text, /Trim it or split it/);
        return !advice.retryable;
      }
    );
  }
});

test('a trap or an invalid array range alone does not establish a memory shortage', async () => {
  const { mappedError } = await import('../../web/app/worker/errors');
  for (const error of [
    new WebAssembly.RuntimeError('unreachable'),
    new WebAssembly.RuntimeError('memory access out of bounds'),
    new RangeError('Pitch arrays must have equal length'),
    new Error('Invalid allocation index'),
  ]) {
    assert.equal(mappedError(error).code, 'ENGINE_ERROR');
  }
});

test('short recordings show the floored duration and the native minimum', async () => {
  const pcm = { samples: new Float32Array(15360), sampleRate: 16000 };
  await assert.rejects(
    savedAnalysis(request('short'), pcm, instantiate, () => {}),
    {
      code: 'INVALID_AUDIO',
      message: 'Recording is 0.9s — too short to analyze. Minimum is 1.0s.',
    }
  );
});

test('48 kHz rail plateaus and wide-band frames span source blocks', async () => {
  const core = await instantiate();
  const rate = 48000;
  const edge = 1 << 18;
  const source = new Float32Array(rate * 6);
  const narrow = new Float64Array(16000 * 6);
  const empty = new Float64Array();
  // A 200 ms segment crosses the first source boundary at 5.46 seconds.
  for (const [pcm, hz, frequency] of [
    [source, rate, 9800],
    [narrow, 16000, 6000],
  ] as const) {
    for (let i = 0; i < hz / 5; i++)
      pcm[Math.round(5.4 * hz) + i] = Math.sin((2 * Math.PI * i * frequency) / hz);
  }
  const { standard, wide } = core.sibilantBatch(narrow, empty, source, rate);
  assert.equal(standard?.peak_freq_hz, 6000);
  assert.equal(wide?.peak_freq_hz, 9800);
  assert.equal(wide?.frame_count, standard?.frame_count);
  source.fill(0);
  source.fill(-1, edge - 1, edge + 1);
  source.fill(1, edge + 2, edge + 5);
  const args = Float64Array.of(rate, -1, 1);
  const first = core.savedMeasure('clipping', source.subarray(0, edge), new Float64Array(4), args);
  const [count] = core.savedMeasure('clipping', source.subarray(edge), first, args);
  assert.equal(count, 5);
  assert.equal(core.savedMeasure('clipping', source, empty, Float64Array.of(rate))[0], 0.000017);
});
