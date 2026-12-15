// A fresh profile per origin keeps release checks out of the operator's recording library.
import assert from 'node:assert/strict';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { chromium, webkit } from 'playwright';
import { workerIdentity } from '../../web/deploy/worker-evidence.mjs';
import { fakeMicrophoneArgs } from './browsers.mjs';
import { expect as baseExpect, skipFirstRun } from './fixtures.mjs';
import { chooseFeminineReference, openInstalledApplication, readRelease } from './releases.mjs';
import { confirmRestore, storedAudio, storedSessions } from './seed.mjs';
import {
  SPEECH_MP3,
  SPEECH_WAV,
  analyze,
  expectPlayback,
  expectSpeechMedian,
  libraryRows,
  medianPitch,
  openSettings,
  recordPlayback,
  reportNotices,
  savePracticeTake,
} from './runtime/studio.mjs';
import { readJson } from '../../web/deploy/release.mjs';

const [dir, origin, stage] = process.argv.slice(2);
assert.ok(['preview', 'live'].includes(stage));
const { release } = await readRelease(dir);
const identity = await workerIdentity(release, await readJson(join(dir, 'delivery.json')));
const expect = baseExpect.configure({ timeout: 30_000 });

async function practiceAndRestore(page, profile, hz) {
  const row = libraryRows(page).filter({ hasText: 'cmu-slt-a0001' });
  await row.getByRole('button', { name: /^More actions/ }).click();
  await page.getByRole('button', { name: 'Set as reference' }).click();
  await expect(row.getByText('Reference', { exact: true })).toBeVisible();
  await savePracticeTake(page);
  await openSettings(page);
  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export backup' }).click();
  const backup = await download;
  const fresh = await profile();
  await openSettings(fresh);
  await fresh.getByLabel('Backup file').setInputFiles({
    name: backup.suggestedFilename(),
    mimeType: 'application/octet-stream',
    buffer: await readFile(await backup.path()),
  });
  await confirmRestore(fresh);
  await expect(fresh.getByText(/^Restored 2 recordings and 1 practice record/)).toBeVisible();
  await fresh.goto(origin + '/#recordings');
  await expect(libraryRows(fresh)).toHaveCount(2);
  const reference = libraryRows(fresh).filter({ hasText: 'cmu-slt-a0001' });
  await expect(reference.getByText('Reference', { exact: true })).toBeVisible();
  await reference.getByRole('button', { name: /^cmu-slt-a0001 / }).click();
  assert.equal(await medianPitch(fresh), hz);
  await expectPlayback(fresh);
}

async function smoke(engine) {
  const output = join(dir + '.evidence', stage + '-' + engine.name());
  await mkdir(output, { recursive: true });
  const mobile = engine === webkit;
  const browser = mobile ? null : await chromium.launch({ args: fakeMicrophoneArgs(SPEECH_WAV) });
  const contexts = [];
  const errors = [];
  const requests = new Set();
  async function profile() {
    const context = mobile
      ? await webkit.launchPersistentContext('', {
          reducedMotion: 'reduce',
          viewport: { width: 390, height: 844 },
          isMobile: true,
          hasTouch: true,
        })
      : await browser.newContext({ reducedMotion: 'reduce' });
    contexts.push(context);
    context.setDefaultTimeout(30_000);
    await context.addInitScript(skipFirstRun);
    await recordPlayback(context);
    context.on('request', (request) => {
      const url = new URL(request.url());
      if (['data:', 'blob:'].includes(url.protocol)) return;
      if (
        url.origin !== origin ||
        request.method() !== 'GET' ||
        request.postDataBuffer() ||
        (url.search && url.pathname !== '/package-service-worker.js') ||
        url.pathname.startsWith('/api/')
      ) {
        errors.push('Unexpected network request');
      }
      requests.add(request.method() + ' ' + url.pathname);
    });
    const page = await context.newPage();
    page.on('pageerror', (error) => errors.push(error.message));
    page.on('websocket', () => errors.push('Unexpected socket'));
    await openInstalledApplication(page, origin + '/#recordings');
    assert.deepEqual(
      await page.evaluate(async () => (await fetch('/release.json')).json()),
      release
    );
    return page;
  }
  try {
    const page = await profile();
    await chooseFeminineReference(page);
    const hz = await analyze(page, SPEECH_WAV);
    expectSpeechMedian(hz);
    await expect(await reportNotices(page)).toHaveCount(0);
    assert.equal((await storedAudio(page)).sha256, identity.fixture);
    const [{ session }] = await storedSessions(page);
    const runtime = session.result.provenance.runtime;
    assert.equal(runtime.application_sha256, identity.application);
    assert.equal(runtime.runtime_manifest_sha256, identity.wasm);
    await page.screenshot({ path: join(output, 'report.png'), animations: 'disabled' });
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    await expectPlayback(page);
    // WebKit has no simulated microphone. Chromium captures the public speech fixture.
    if (!mobile) await practiceAndRestore(page, profile, hz);
    await page.context().setOffline(true);
    await page.goto(origin + '/#recordings');
    await page.reload({ waitUntil: 'commit' });
    await expect(libraryRows(page)).toHaveCount(mobile ? 1 : 2);
    await libraryRows(page)
      .getByRole('button', { name: /^cmu-slt-a0001 / })
      .click();
    assert.equal(await medianPitch(page), hz);
    await expectPlayback(page);
    expectSpeechMedian(await analyze(page, SPEECH_MP3));
    await expect
      .poll(async () => (await storedSessions(page)).filter((row) => row.session.result).length)
      .toBe(mobile ? 2 : 3);
    if (mobile) await page.getByRole('button', { name: 'Back to Recordings' }).click();
    await expect(libraryRows(page)).toHaveCount(mobile ? 2 : 3);
    assert.deepEqual(errors, []);
    const evidence = {
      identity,
      version: page.context().browser().version(),
      requests: [...requests],
    };
    await writeFile(join(output, 'requests.json'), JSON.stringify(evidence, null, 2));
    console.log(stage, engine.name(), 'passed', identity.application);
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
    await browser?.close();
  }
}

const timer = setTimeout(() => {
  console.error('Release browser checks timed out');
  process.exit(1);
}, 300_000);
try {
  await Promise.all([smoke(chromium), smoke(webkit)]);
} finally {
  clearTimeout(timer);
}
