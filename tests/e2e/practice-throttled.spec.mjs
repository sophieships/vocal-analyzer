// VOCAL_ANALYZER_RUN_THROTTLE=1 make web-e2e E2E_ARGS='practice-throttled.spec.mjs --project=chromium --workers=1'
import { expect, test } from './fixtures.mjs';
import { fakeMicrophone, playTone } from './browsers.mjs';
import { startPracticeTake, takeLogged } from './releases.mjs';
import { storedAudio, storedSessions } from './seed.mjs';
import { libraryRows, medianPitch } from './runtime/studio.mjs';

test.use({ launchOptions: fakeMicrophone() });

// Observe capture before the app transfers each buffer. A delayed preview may skip
// packets, but every microphone sample must reach the recording exactly once.
function observeCapture() {
  const trace = (window.captureTrace = { chunks: [], frames: 0, preview: 0, results: [] });
  window.AudioWorkletNode = class extends AudioWorkletNode {
    constructor(...args) {
      super(...args);
      if (args[1] !== 'mic-capture-processor') return;
      this.port.addEventListener('message', ({ data }) => {
        if (data.type === 'flushed') trace.flushed = data.totalFrames;
        if (data.type !== 'pcm') return;
        trace.firstPcm ??= performance.now();
        trace.rate ??= data.sampleRate;
        if (data.sequence !== trace.chunks.length || data.startFrame !== trace.frames)
          trace.discontinuity = data.sequence;
        trace.frames += data.frameCount;
        trace.chunks.push(new Float32Array(data.buffer.slice(0)));
      });
    }
  };
  window.Worker = class extends Worker {
    constructor(...args) {
      super(...args);
      this.addEventListener('message', ({ data }) => {
        if (data.type === 'result' && data.jobId) trace.results.push(performance.now());
        if (data.type === 'packets') trace.preview += data.packets.length;
      });
    }
  };
  document.addEventListener(
    'click',
    (event) => {
      const button = event.target.closest('button');
      if (!button || button.textContent.trim() !== 'Save and analyze') return;
      trace.save = performance.now();
      const view = document.querySelector('#practice-view');
      const observer = new MutationObserver(() => {
        if (!view.textContent.includes('The full reading is ready')) return;
        trace.ready = performance.now();
        observer.disconnect();
      });
      observer.observe(view, { childList: true, subtree: true, characterData: true });
    },
    true
  );
}

async function checkCapture(page) {
  const sample = await page.evaluate(async () => {
    const t = window.captureTrace;
    const dir = await (await navigator.storage.getDirectory()).getDirectoryHandle('vocal-analyzer');
    const [file] = await Array.fromAsync(dir.values());
    const wav = await (await file.getFile()).arrayBuffer();
    const stored = new Int16Array(wav, 44);
    let offset = 0;
    let maxError = 0;
    for (const chunk of t.chunks)
      for (const x of chunk) maxError = Math.max(maxError, Math.abs(stored[offset++] - x * 32767));
    return {
      discontinuity: t.discontinuity,
      frames: t.frames,
      flushed: t.flushed,
      rate: t.rate,
      savedRate: new DataView(wav).getUint32(24, true),
      samples: stored.length,
      maxError,
      chunks: t.chunks.length,
      preview: t.preview,
    };
  });
  expect(sample.discontinuity).toBeUndefined();
  expect(sample.flushed).toBe(sample.frames);
  expect(sample.samples).toBe(sample.frames);
  expect(sample.savedRate).toBe(sample.rate);
  // One half of a 16-bit step plus rounding of the float32 product.
  expect(sample.maxError).toBeLessThan(0.502);
  expect(sample.frames / sample.rate).toBeGreaterThanOrEqual(4);
  expect(sample.preview).toBeGreaterThan(0);
  return {
    durationSeconds: sample.frames / sample.rate,
    capturedChunks: sample.chunks,
    previewPackets: sample.preview,
  };
}

if (process.env.VOCAL_ANALYZER_RUN_THROTTLE === '1') {
  for (const mode of ['immediate', 'prepared', 'recovered']) {
    test(`Practice keeps all samples at 6× CPU slowdown with ${mode} Save`, async ({
      browserName,
      context,
      page,
    }) => {
      test.skip(browserName !== 'chromium', 'Requires Chromium CPU throttling');
      test.setTimeout(120_000);
      const cdp = await context.newCDPSession(page);
      try {
        await playTone(context, [[200, 1]]);
        await page.addInitScript(observeCapture);
        await page.goto(process.env.E2E_ORIGIN + '#practice');
        await cdp.send('Emulation.setCPUThrottlingRate', { rate: 6 });
        await startPracticeTake(page);
        const gauge = page.locator('#practice-view .va-gauge[data-metric="pitch"] .lg-value');
        await expect(gauge).toHaveText('200', { timeout: 15_000 });
        const pitchObservedMs = await page.evaluate(
          () => performance.now() - window.captureTrace.firstPcm
        );
        await takeLogged(page, 4);
        await expect(gauge).toHaveText('200');
        await page.getByRole('button', { name: 'Stop', exact: true }).click();
        await expect(page.getByRole('region', { name: 'Take recap' })).toBeVisible();

        let audio;
        let capture;
        if (mode === 'recovered') {
          capture = await checkCapture(page);
          audio = await storedAudio(page);
          await page.reload();
          const offer = page.getByRole('region', { name: 'Unsaved recordings' });
          await offer.getByRole('button', { name: 'Save and analyze' }).click();
          await expect(offer.getByText('The take was saved', { exact: true })).toBeVisible();
        } else {
          if (mode === 'prepared')
            await page.waitForFunction(() => window.captureTrace.results.length > 0);
          await page
            .locator('.va-transport__actions')
            .getByRole('button', { name: 'Save and analyze' })
            .click();
          await expect(page.getByText('The full reading is ready')).toBeVisible({
            timeout: 60_000,
          });
          capture = await checkCapture(page);
        }
        await expect
          .poll(
            async () => (await storedSessions(page)).filter(({ session }) => session.result).length,
            { timeout: 60_000 }
          )
          .toBe(1);
        const timings = await page.evaluate(() => {
          const { save, ready, results } = window.captureTrace;
          return {
            saveToReadingMs: ready == null ? null : ready - save,
            resultBeforeSave: results[0] <= save,
            analyses: results.length,
          };
        });
        expect(timings.analyses).toBe(1);
        if (mode === 'prepared') expect(timings.resultBeforeSave).toBe(true);
        if (mode !== 'recovered') expect(timings.saveToReadingMs).toBeGreaterThan(0);
        if (audio) expect(await storedAudio(page)).toEqual(audio);
        console.log(JSON.stringify({ mode, pitchObservedMs, ...capture, ...timings }));
        await page.goto(process.env.E2E_ORIGIN + '#recordings');
        const rows = libraryRows(page);
        await expect(rows).toHaveCount(1);
        await rows.locator('.va-row__main').click();
        expect(await medianPitch(page)).toBe(200);
      } finally {
        await cdp.send('Emulation.setCPUThrottlingRate', { rate: 1 });
        await cdp.detach();
      }
    });
  }
}
