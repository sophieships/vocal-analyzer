import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { expect, skipFirstRun, test } from './fixtures.mjs';
import {
  assembleRelease,
  controlled,
  openInstalledApplication,
  readRelease,
  site,
  update,
} from './releases.mjs';
import {
  SPEECH_WAV,
  expectSpeechMedian,
  libraryRows,
  medianPitch,
  upload,
} from './runtime/studio.mjs';
import { skipWithoutFileSystem, storedAudio, storedSessions } from './seed.mjs';

// The worker waits for the journal write before it can start the second stage.
// Hold its acknowledgement so even a short recording can be interrupted there.
async function interrupt(page) {
  await page.evaluate(() => {
    const send = Worker.prototype.postMessage;
    window.savedStage = new Promise((resolve) => {
      Worker.prototype.postMessage = function (message, transfer) {
        if (message.request?.type === 'analyze') {
          const { jobId } = message.request;
          this.addEventListener('message', ({ data, ports }) => {
            if (data instanceof Blob && ports.length) {
              ports[0].postMessage = (saved) => resolve({ jobId, saved });
            }
          });
        }
        return send.call(this, message, transfer);
      };
    });
  });
  await upload(page, SPEECH_WAV);
  const { jobId, saved } = await page.evaluate(() => window.savedStage);
  expect(saved).toBe(true);
  return jobId;
}

function checkpoint(page, jobId) {
  return page.evaluate(async (id) => {
    const done = (request) =>
      new Promise((resolve, reject) => {
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
      });
    const db = await done(indexedDB.open('vocal-analyzer'));
    try {
      const journal = db.transaction('analysis_journal').objectStore('analysis_journal');
      const row = await done(journal.get(id));
      return row && { stage: row.stage, sha256: row.inputSha256, bytes: row.payload.size };
    } finally {
      db.close();
    }
  }, jobId);
}

for (const changed of [false, true]) {
  const outcome = changed
    ? 'recomputes after a release update'
    : 'restores saved pitch and formants';
  test(`offline retry of an interrupted upload ${outcome}`, async ({
    browser,
    browserName,
    headless,
  }) => {
    test.setTimeout(60_000);
    const first = await readRelease(process.env.E2E_RELEASE_DIR);
    // WebKit exposes the origin private file system only in a persistent profile.
    const context =
      browserName === 'webkit'
        ? await browser
            .browserType()
            .launchPersistentContext('', { headless, reducedMotion: 'reduce' })
        : await browser.newContext({ reducedMotion: 'reduce' });
    const server = await site(first);
    try {
      await context.addInitScript(skipFirstRun);
      const page = await context.newPage();
      await skipWithoutFileSystem(page, server.url);
      await controlled(page);
      const id = await interrupt(page);
      const sha256 = createHash('sha256').update(readFileSync(SPEECH_WAV)).digest('hex');
      const saved = await checkpoint(page, id);
      expect(saved).toMatchObject({ stage: 'stage1', sha256 });
      expect(saved.bytes).toBeGreaterThan(0);
      expect(await storedSessions(page)).toHaveLength(0);
      expect((await storedAudio(page)).sha256).toBe(sha256);

      let current = first;
      if (changed) {
        current = await assembleRelease({ runtimeId: 'resume-next' }, { previous: first.dir });
        expect(current.release.releaseId).not.toBe(first.release.releaseId);
        const updated = await update(context, page, server, current);
        await updated.close();
      } else await page.close();
      await server.close();
      const offline = await context.newPage();
      // The closed tab no longer holds the Web Lock. Let its one-minute lease expire.
      await offline.clock.setFixedTime(new Date(Date.now() + 120_000));
      await openInstalledApplication(offline, server.url + '#recordings');
      const rows = libraryRows(offline);
      await expect(rows).toContainText(/interrupted/i);
      await offline.evaluate(() => {
        const send = Worker.prototype.postMessage;
        window.stages = [];
        Worker.prototype.postMessage = function (message, transfer) {
          if (message.request?.type === 'analyze') {
            this.addEventListener('message', ({ data }) => {
              if (data.type === 'progress') window.stages.push(data.progress.message);
            });
          }
          return send.call(this, message, transfer);
        };
      });
      await rows.getByRole('button', { name: /^Try again cmu-slt-a0001/ }).click();
      await expect(rows).toHaveCount(1);
      expectSpeechMedian(await medianPitch(offline));
      const stages = await offline.evaluate(() => window.stages);
      const measure = 'Measuring pitch';
      const restore = 'Restoring pitch and formants';
      expect(stages).toContain(changed ? measure : restore);
      expect(stages).not.toContain(changed ? restore : measure);
      const sessions = await storedSessions(offline);
      expect(sessions).toHaveLength(1);
      expect(sessions[0].session).toMatchObject({
        id,
        has_audio: true,
        result: {
          provenance: {
            input_sha256: sha256,
            runtime: { application_sha256: current.release.releaseId },
          },
        },
      });
      expect((await storedAudio(offline)).sha256).toBe(sha256);
      expect(await checkpoint(offline, id)).toBeUndefined();
    } finally {
      await Promise.all([server.close(), context.close()]);
    }
  });
}
