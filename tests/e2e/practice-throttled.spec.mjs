// VOCAL_ANALYZER_RUN_THROTTLE=1 make web-e2e E2E_ARGS='practice-throttled.spec.mjs --project=chromium --workers=1'
// Set VOCAL_ANALYZER_PRACTICE_SECONDS to 120 for a guided warmup or 300 for automatic Stop.
import { expect, test } from './fixtures.mjs';
import { fakeMicrophone, playTone } from './browsers.mjs';
import {
  chooseFeminineReference,
  chooseTakeSetting,
  openTakeSettings,
  readRelease,
  startPracticeTake,
  takeLogged,
} from './releases.mjs';
import { storedAudio, storedSessions } from './seed.mjs';
import { sampleRss } from './process-memory.mjs';
import { expectPlayback, libraryRows, medianPitch, recordPlayback } from './runtime/studio.mjs';

test.use({ launchOptions: fakeMicrophone() });

// Observe capture before the app transfers each buffer. A delayed preview may skip
// packets, but every microphone sample must reach the recording exactly once.
function observeCapture({ cap, delayPreview }) {
  const trace = (window.captureTrace = {
    chunks: 0,
    frames: 0,
    block: new Int16Array(32768),
    hashes: [],
    preview: 0,
    results: [],
    requests: [],
    dropped: 0,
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
        if (cap && trace.frames >= trace.rate * cap) return;
        if (data.sequence !== trace.chunks || data.startFrame !== trace.frames)
          trace.discontinuity = data.sequence;
        trace.chunks++;
        // Web Crypto snapshots each full block. Keep only its digest during long takes.
        const samples = new Float32Array(data.buffer);
        const count = cap
          ? Math.min(samples.length, trace.rate * cap - trace.frames)
          : samples.length;
        for (let i = 0; i < count; i++) {
          const scaled = Math.fround(samples[i] * 32767);
          const rounded = Math.round(scaled);
          trace.block[trace.frames++ % trace.block.length] =
            rounded % 2 && rounded - scaled === 0.5 ? rounded - 1 : rounded;
          if (trace.frames % trace.block.length === 0)
            trace.hashes.push(crypto.subtle.digest('SHA-256', trace.block));
        }
        if (cap && trace.frames === trace.rate * cap) mark('limit');
      });
    }
  };
  window.Worker = class extends Worker {
    constructor(...args) {
      super(...args);
      this.addEventListener('message', ({ data }) => {
        if (data.type === 'result' && data.jobId) {
          trace.results.push(mark('workerResult'));
          trace.heapBytes = data.heapBytes;
          trace.analyzer = this;
        }
        if (data.type === 'closed') mark('liveClosed');
        if (data.type === 'packets') trace.preview += data.packets.length;
      });
    }
    terminate() {
      this.retired = true;
      super.terminate();
    }
    postMessage(message, ...args) {
      if (message?.request?.type === 'analyze') {
        mark('workerStart');
        trace.requests.push(message.request.jobId);
      }
      if (message?.kind === 'live' && message.type === 'feed') {
        trace.dropped = message.droppedPackets;
        // Delay a single preview without blocking microphone capture or the page.
        if (delayPreview && message.sequence === 40) {
          setTimeout(() => super.postMessage(message, ...args), 350);
          return;
        }
      }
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
        const title = Array.from(view.querySelectorAll('.va-notice__title')).find(
          (node) => node.textContent === 'The full reading is ready'
        );
        if (!title?.checkVisibility({ visibilityProperty: true })) return;
        trace.ready = performance.now();
        observer.disconnect();
      });
      observer.observe(view, { childList: true, subtree: true, characterData: true });
    },
    true
  );
}

async function checkCapture(page, seconds) {
  const sample = await page.evaluate(async () => {
    const t = window.captureTrace;
    const dir = await (await navigator.storage.getDirectory()).getDirectoryHandle('vocal-analyzer');
    const [file] = await Array.fromAsync(dir.values());
    const wav = await file.getFile();
    const tail = t.frames % t.block.length;
    if (tail) t.hashes.push(crypto.subtle.digest('SHA-256', t.block.subarray(0, tail)));
    for (const [i, hash] of t.hashes.entries()) {
      const start = 44 + i * t.block.byteLength;
      const bytes = await wav.slice(start, start + t.block.byteLength).arrayBuffer();
      const actual = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
      if (new Uint8Array(await hash).some((byte, j) => byte !== actual[j]))
        throw new Error(`Recording differs from captured PCM in block ${i}`);
    }
    return {
      discontinuity: t.discontinuity,
      dropped: t.dropped,
      liveClosed: t.phases.liveClosed,
      stoppedAt: performance.timeOrigin + (t.phases.stop ?? t.phases.limit),
      audioAt: performance.timeOrigin + t.phases.held,
      frames: t.frames,
      flushed: t.flushed,
      rate: t.rate,
      savedRate: new DataView(await wav.slice(0, 44).arrayBuffer()).getUint32(24, true),
      samples: (wav.size - 44) / 2,
      chunks: t.chunks,
      preview: t.preview,
    };
  });
  expect(sample.liveClosed).toBeGreaterThan(0);
  expect(sample.audioAt).toBeGreaterThanOrEqual(sample.stoppedAt);
  expect(sample.discontinuity).toBeUndefined();
  // At the limit the app closes the input immediately, without requesting a flush.
  if (seconds === 300) expect(sample.frames).toBe(300 * sample.rate);
  else expect(sample.flushed).toBe(sample.frames);
  expect(sample.samples).toBe(sample.frames);
  expect(sample.savedRate).toBe(sample.rate);
  expect(sample.frames / sample.rate).toBeGreaterThanOrEqual(seconds);
  expect(sample.preview).toBeGreaterThan(0);
  return {
    audioAt: sample.audioAt,
    stopToAudioMs: sample.audioAt - sample.stoppedAt,
    droppedPreviews: sample.dropped,
    durationSeconds: sample.frames / sample.rate,
    savedSamples: sample.samples,
    capturedChunks: sample.chunks,
    previewPackets: sample.preview,
  };
}

// Inspect the saved link without parsing a full five-minute report in the probe.
async function savedTake(page) {
  return page.evaluate(async () => {
    const read = (request) =>
      new Promise((resolve, reject) => {
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
      });
    const db = await read(indexedDB.open('vocal-analyzer'));
    try {
      const tx = db.transaction(['sessions', 'jobs', 'settings']);
      const [sessions, jobs, records] = await Promise.all([
        read(tx.objectStore('sessions').getAll()),
        read(tx.objectStore('jobs').getAll()),
        read(
          tx
            .objectStore('settings')
            .getAll(IDBKeyRange.bound('practice-record:', 'practice-record:\uffff'))
        ),
      ]);
      const bytes = await sessions[0].session.result.arrayBuffer();
      return {
        digest: Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))),
        ids: jobs.map((row) => row.job.id),
        reports: sessions.filter((row) => row.session.result).map((row) => row.recordId),
        jobs: jobs.map((row) => row.job.input.record_id),
        records: records.map(({ id, stage_kind }) => ({ id, stage_kind })),
      };
    } finally {
      db.close();
    }
  });
}

if (process.env.VOCAL_ANALYZER_RUN_THROTTLE === '1') {
  const rate = Number(process.env.VOCAL_ANALYZER_PRACTICE_CPU ?? 6);
  if (![1, 6].includes(rate)) throw new Error('Specify CPU rate 1 or 6.');
  const requested = process.env.VOCAL_ANALYZER_PRACTICE_SECONDS;
  const seconds = Number(requested ?? 4);
  if (!Number.isInteger(seconds) || seconds < 4 || seconds > 300)
    throw new Error('Specify a whole number of seconds from 4 to 300.');
  const modes = requested
    ? [seconds === 300 ? 'cap' : 'guided']
    : ['immediate', 'prepared', 'recovered', 'calibrated', 'delayed'];
  for (const mode of modes) {
    test(`Practice keeps all samples at ${rate}× CPU slowdown with ${mode} Save`, async ({
      browserName,
      context,
      page,
    }, testInfo) => {
      test.skip(browserName !== 'chromium', 'Requires Chromium CPU throttling');
      const analysisTimeout = Math.max(60_000, seconds * 1000);
      test.setTimeout(seconds * 1500 + analysisTimeout + 60_000);
      const cdp = await context.newCDPSession(page);
      const initialRssKiB = await sampleRss();
      expect(initialRssKiB).toBeGreaterThan(0);
      let peakRssKiB = initialRssKiB;
      const sampler = setInterval(async () => {
        peakRssKiB = Math.max(peakRssKiB, await sampleRss());
      }, 250);
      try {
        await playTone(context, [[200, 1]]);
        await recordPlayback(context);
        await page.addInitScript(observeCapture, {
          cap: mode === 'cap' ? seconds : 0,
          delayPreview: mode === 'delayed',
        });
        await page.goto(process.env.E2E_ORIGIN + '#practice');
        await cdp.send('Emulation.setCPUThrottlingRate', { rate });
        if (mode === 'calibrated') await chooseTakeSetting(page, 'Show', 'Both');
        if (mode === 'guided') {
          await chooseFeminineReference(page);
          await page
            .getByRole('button', { name: "Today's session is ready: Higher pitch", exact: true })
            .click();
          await expect(page.getByRole('heading', { name: 'Warmup, straw hum' })).toBeVisible();
          await page.getByRole('button', { name: 'Start', exact: true }).click();
        } else await startPracticeTake(page);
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
        if (mode === 'cap') {
          const ended = page
            .getByRole('alert')
            .filter({ hasText: 'Recording reached the limit of 5 minutes.' });
          await expect(ended).toBeVisible({ timeout: seconds * 1500 });
          await ended.getByRole('button', { name: 'Review the take', exact: true }).click();
        } else {
          await takeLogged(page, seconds);
          await expect(gauge).toHaveText('200');
          await page.getByRole('button', { name: 'Stop', exact: true }).click();
        }
        await expect(page.getByRole('region', { name: 'Take recap' })).toBeVisible();

        let audio;
        let capture;
        if (mode === 'recovered') {
          capture = await checkCapture(page, seconds);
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
            timeout: analysisTimeout,
          });
          capture = await checkCapture(page, seconds);
        }
        await page.waitForFunction(() => window.captureTrace.phases.done != null, null, {
          timeout: 60_000,
        });
        clearInterval(sampler);
        const saved = await savedTake(page);
        expect(saved.records).toHaveLength(1);
        const [{ id, stage_kind }] = saved.records;
        expect(id).toBeTruthy();
        expect(stage_kind).toBe(mode === 'guided' ? 'warmup' : null);
        expect(saved.jobs).toEqual([id]);
        expect(saved.reports).toEqual([id]);
        if (mode === 'immediate' && process.env.E2E_RELEASE) {
          const { release } = await readRelease(process.env.E2E_RELEASE);
          const [{ session }] = await storedSessions(page);
          expect(session.result.provenance.runtime.application_sha256).toBe(release.releaseId);
        }
        const { audioAt, ...recording } = capture;
        const { requests, ...timings } = await page.evaluate((audioAt) => {
          const { save, ready, results, phases, requests, analyzer, heapBytes } =
            window.captureTrace;
          const held = audioAt - performance.timeOrigin;
          return {
            // Negative offsets are work already completed when Save was clicked.
            msFromSave: Object.fromEntries(
              Object.entries(phases).map(([name, time]) => [name, Math.round(time - save)])
            ),
            requests,
            released: analyzer.retired || analyzer.onmessage === null,
            heapBytes,
            audioToSaveMs: save - held,
            audioToReportMs: phases.done - held,
            saveToPracticeMs: phases.practiceSaved - save,
            saveToReportMs: phases.done - save,
            reportToReadingMs: ready == null ? null : ready - phases.done,
            workerMs: phases.workerResult - phases.workerStart,
            saveToReadingMs: ready == null ? null : ready - save,
            resultBeforeSave: results[0] <= save,
            analyses: results.length,
          };
        }, audioAt);
        expect(requests).toEqual(saved.ids);
        expect(timings.heapBytes).toBeGreaterThan(0);
        expect(timings.workerMs).toBeGreaterThan(0);
        expect(timings.released).toBe(true);
        expect(timings.audioToSaveMs).toBeGreaterThanOrEqual(0);
        expect(timings.saveToPracticeMs).toBeGreaterThanOrEqual(0);
        expect(timings.saveToReportMs).toBeGreaterThanOrEqual(0);
        if (mode !== 'recovered') expect(timings.reportToReadingMs).toBeGreaterThanOrEqual(0);
        if (mode === 'delayed') expect(recording.droppedPreviews).toBeGreaterThan(0);
        expect(timings.analyses).toBe(1);
        if (mode === 'prepared') expect(timings.resultBeforeSave).toBe(true);
        if (seconds > 15 || mode === 'calibrated' || mode === 'recovered')
          expect(timings.msFromSave.workerStart).toBeGreaterThanOrEqual(0);
        if (mode !== 'recovered') expect(timings.saveToReadingMs).toBeGreaterThan(0);
        if (audio) expect(await storedAudio(page)).toEqual(audio);
        await page.reload();
        expect(await savedTake(page)).toEqual(saved);
        await page.goto(process.env.E2E_ORIGIN + '#recordings');
        const rows = libraryRows(page);
        await expect(rows).toHaveCount(1);
        await rows.locator('.va-row__main').click();
        expect(await medianPitch(page)).toBe(200);
        const length = Math.round(recording.durationSeconds);
        await expectPlayback(
          page,
          Math.floor(length / 60) + ':' + String(length % 60).padStart(2, '0')
        );
        console.log(
          JSON.stringify({
            mode,
            rate,
            run: testInfo.repeatEachIndex,
            pitchObservedMs,
            initialRssKiB,
            peakRssKiB,
            ...recording,
            ...timings,
          })
        );
      } finally {
        clearInterval(sampler);
        await cdp.send('Emulation.setCPUThrottlingRate', { rate: 1 });
        await cdp.detach();
      }
    });
  }
}
