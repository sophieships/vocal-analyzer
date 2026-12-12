// VOCAL_ANALYZER_RUN_THROTTLE=1 make web-e2e E2E_ARGS='practice-throttled.spec.mjs --project=chromium --workers=1'
import { expect, test } from './fixtures.mjs';
import { fakeMicrophone, playTone } from './browsers.mjs';
import { chooseTakeSetting, openTakeSettings, startPracticeTake, takeLogged } from './releases.mjs';
import { storedAudio, storedSessions } from './seed.mjs';
import { libraryRows, medianPitch } from './runtime/studio.mjs';

test.use({ launchOptions: fakeMicrophone() });

// Observe capture before the app transfers each buffer. A delayed preview may skip
// packets, but every microphone sample must reach the recording exactly once.
function observeCapture() {
  const trace = (window.captureTrace = {
    chunks: [],
    frames: 0,
    preview: 0,
    results: [],
    phases: {},
  });
  const mark = (name) => (trace.phases[name] ??= performance.now());
  // A successful request can still be rolled back. Time the transaction's completion.
  for (const method of ['add', 'put', 'get']) {
    const original = IDBObjectStore.prototype[method];
    IDBObjectStore.prototype[method] = function (...args) {
      const request = original.apply(this, args);
      if (method === 'get') {
        if (this.name === 'sessions' && trace.phases.done)
          request.addEventListener('success', () => mark('sessionRead'));
      } else {
        const job = this.name === 'jobs' && args[0].job.status;
        const practice =
          this.name === 'settings' &&
          typeof args[1] === 'string' &&
          args[1].startsWith('practice-record:');
        if (job || practice) {
          const name = practice ? 'practiceSaved' : job;
          this.transaction.addEventListener('complete', () => mark(name));
        }
      }
      return request;
    };
  }
  window.AudioWorkletNode = class extends AudioWorkletNode {
    constructor(...args) {
      super(...args);
      if (args[1] !== 'mic-capture-processor') return;
      this.port.addEventListener('message', ({ data }) => {
        if (data.type === 'flushed') {
          mark('flushed');
          trace.flushed = data.totalFrames;
        }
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
        if (data.type === 'result' && data.jobId) trace.results.push(mark('workerResult'));
        if (data.type === 'packets') trace.preview += data.packets.length;
      });
    }
    postMessage(message, ...args) {
      if (message?.request?.type === 'analyze') mark('workerStart');
      super.postMessage(message, ...args);
    }
  };
  document.addEventListener(
    'click',
    (event) => {
      const button = event.target.closest('button');
      const label = button?.getAttribute('aria-label') || button?.textContent.trim();
      if (label === 'Stop') mark('stop');
      if (label !== 'Save and analyze') return;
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
  for (const mode of ['immediate', 'prepared', 'recovered', 'calibrated']) {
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
        if (mode === 'calibrated') await chooseTakeSetting(page, 'Show', 'Both');
        await startPracticeTake(page);
        const gauge = page.locator('#practice-view .va-gauge[data-metric="pitch"] .lg-value');
        await expect(gauge).toHaveText('200', { timeout: 15_000 });
        const pitchObservedMs = await page.evaluate(
          () => performance.now() - window.captureTrace.firstPcm
        );
        if (mode === 'calibrated') {
          const sheet = await openTakeSettings(page);
          await sheet.getByRole('button', { name: 'Calibrate vowel' }).click();
          await expect(sheet.locator('.va-snapshot__live')).toHaveText(
            /\((?:[5-9]\d|\d{3,}) voiced frames\)/
          );
          await sheet.getByRole('button', { name: 'Lock vowel baseline' }).click();
          await expect(sheet.locator('.va-snapshot__caption')).toContainText('Vowel baseline');
          await sheet.getByRole('button', { name: 'Close', exact: true }).click();
        }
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
          const { save, ready, results, phases } = window.captureTrace;
          return {
            // Negative offsets are work already completed when Save was clicked.
            msFromSave: Object.fromEntries(
              Object.entries(phases).map(([name, time]) => [name, Math.round(time - save)])
            ),
            saveToReadingMs: ready == null ? null : ready - save,
            resultBeforeSave: results[0] <= save,
            analyses: results.length,
          };
        });
        expect(timings.analyses).toBe(1);
        if (mode === 'prepared') expect(timings.resultBeforeSave).toBe(true);
        if (mode === 'calibrated') expect(timings.msFromSave.workerStart).toBeGreaterThanOrEqual(0);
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
