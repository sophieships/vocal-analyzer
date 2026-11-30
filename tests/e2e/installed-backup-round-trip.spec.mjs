// A backup moves from the browser version to the installed app and back. The browser exports a
// saved recording; the installed app previews and restores that file through its API and exports
// its own backup, which a new browser profile restores. Undo then removes the restored recording.
//
// The installed app runs from this checkout (installed-app.mjs). The file format does not depend
// on the engine, so the test runs in Chromium only, which also keeps that build to one.
import { readFile } from 'node:fs/promises';
import { expect, skipFirstRun, test } from './fixtures.mjs';
import { startInstalledApp } from './installed-app.mjs';
import { confirmRestore, reportBackup, restoreBackup, skipWithoutFileSystem } from './seed.mjs';

const NOTHING = { sessions: 0, unfinished_analyses: 0, practice_records: 0, speaker_references: 0 };
let app;
let installed;

test.beforeAll(async ({ browserName }) => {
  test.skip(browserName !== 'chromium', 'The backup format is the same in every engine');
  test.setTimeout(240_000);
  app = await startInstalledApp();
  installed = app.origin;
});

test.afterAll(async () => {
  await app?.close();
});

test('a backup goes from the browser version to the installed app and back', async ({
  page,
  browser,
  request,
}) => {
  await skipWithoutFileSystem(page, process.env.E2E_ORIGIN);
  await restoreBackup(page, process.env.E2E_ORIGIN, reportBackup(['2026-10-01T10:00:00.000Z']));
  const downloaded = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export backup' }).click();
  const saved = test.info().outputPath('browser.vab');
  await (await downloaded).saveAs(saved);
  const fromBrowser = await readFile(saved);
  const upload = {
    file: { name: 'browser.vab', mimeType: 'application/octet-stream', buffer: fromBrowser },
  };

  const preview = await request.post(`${installed}/api/v1/backup/restore?dry_run=true`, {
    multipart: upload,
  });
  expect(preview.status()).toBe(200);
  expect(await preview.json()).toMatchObject({
    dry_run: true,
    added: { ...NOTHING, sessions: 1 },
    skipped: NOTHING,
  });
  expect((await (await request.get(`${installed}/api/v1/sessions`)).json()).items).toEqual([]);

  const restored = await request.post(`${installed}/api/v1/backup/restore`, { multipart: upload });
  expect(restored.status()).toBe(200);
  expect(await restored.json()).toMatchObject({
    dry_run: false,
    added: { ...NOTHING, sessions: 1 },
  });
  const sessions = (await (await request.get(`${installed}/api/v1/sessions`)).json()).items;
  // The browser session has no name, so the installed app names it after the recording.
  expect(sessions.map((session) => [session.id, session.label])).toEqual([
    ['take-1', 'take-1.wav'],
  ]);
  const audio = await request.get(`${installed}/api/v1/sessions/take-1/audio`);
  // The silent recording is a 44-byte header and 32,000 bytes of samples.
  expect((await audio.body()).length).toBe(32_044);

  const fromInstalled = await request.get(`${installed}/api/v1/backup`);
  expect(fromInstalled.status()).toBe(200);
  const context = await browser.newContext();
  await context.addInitScript(skipFirstRun);
  const fresh = await context.newPage();
  await fresh.goto(`${process.env.E2E_ORIGIN}#settings`);
  await fresh.getByLabel('Backup file').setInputFiles({
    name: 'installed.vab',
    mimeType: 'application/octet-stream',
    buffer: await fromInstalled.body(),
  });
  await confirmRestore(fresh);
  await expect(fresh.getByText(/^Restored 1 recording\./)).toBeVisible();
  await context.close();

  const undone = await request.post(`${installed}/api/v1/backup/restore/undo`);
  expect(await undone.json()).toEqual({
    removed: { recordings: 1, practice_records: 0, speaker_references: 0 },
    kept: [],
  });
  expect((await (await request.get(`${installed}/api/v1/sessions`)).json()).items).toEqual([]);
});
