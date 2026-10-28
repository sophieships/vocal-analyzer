// A backup moves from the browser version to the installed app and back. The browser exports a
// saved recording; the installed app previews and restores that file through its API and exports
// its own backup, which a new browser profile imports. Undo then removes the restored recording.
//
// The installed app runs from this checkout (`uv run --extra web vocal-analyzer serve`) on a free
// port, with its data and config folders in a new temporary directory, after `npm run build`
// writes the installed frontend bundle its startup check requires. The file format does not
// depend on the engine, so the test runs in Chromium only, which also keeps that build to one.
import { spawn, spawnSync } from 'node:child_process';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { createServer } from 'node:net';
import { tmpdir } from 'node:os';
import { resolve } from 'node:path';
import { expect, skipFirstRun, test } from './fixtures.mjs';
import { importBackup, reportBackup, skipWithoutFileSystem } from './seed.mjs';

const ROOT = resolve(import.meta.dirname, '../..');
const NOTHING = { sessions: 0, unfinished_analyses: 0, practice_records: 0, speaker_references: 0 };
let installed;
let server;
let folders;

const freePort = () => new Promise((done, fail) => {
  const probe = createServer().once('error', fail).listen(0, '127.0.0.1', () => {
    const { port } = probe.address();
    probe.close(() => done(port));
  });
});

async function untilServing(origin, child) {
  const deadline = Date.now() + 90_000;
  while (Date.now() < deadline) {
    if (child.exitCode !== null) throw new Error(`The installed app exited with ${child.exitCode}`);
    const answer = await fetch(`${origin}/api/v1/config`).catch(() => null);
    if (answer?.ok) return;
    await new Promise(next => setTimeout(next, 250));
  }
  throw new Error('The installed app did not start within 90 s');
}

test.beforeAll(async ({ browserName }) => {
  test.skip(browserName !== 'chromium', 'The backup format is the same in every engine');
  test.setTimeout(240_000);
  const build = spawnSync('npm', ['run', 'build'], { cwd: ROOT, encoding: 'utf8' });
  if (build.status !== 0) throw new Error(`The installed frontend build failed:\n${build.stderr}`);
  folders = await mkdtemp(resolve(tmpdir(), 'vocal-installed-'));
  const port = await freePort();
  installed = `http://127.0.0.1:${port}`;
  server = spawn('uv', ['run', '--extra', 'web', 'vocal-analyzer', 'serve', '--host', '127.0.0.1', '--port', String(port), '--no-open'], {
    cwd: ROOT,
    env: { ...process.env, VOCAL_ANALYZER_DATA_DIR: resolve(folders, 'data'), VOCAL_ANALYZER_CONFIG_DIR: resolve(folders, 'config') },
    stdio: 'ignore',
  });
  await untilServing(installed, server);
});

test.afterAll(async () => {
  server?.kill();
  if (folders) await rm(folders, { recursive: true, force: true });
});

test('a backup goes from the browser version to the installed app and back', async ({ page, browser, request }) => {
  await skipWithoutFileSystem(page, process.env.E2E_ORIGIN);
  await importBackup(page, process.env.E2E_ORIGIN, reportBackup(['2026-10-01T10:00:00.000Z']));
  const downloaded = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export backup' }).click();
  const saved = test.info().outputPath('browser.vab');
  await (await downloaded).saveAs(saved);
  const fromBrowser = await readFile(saved);
  const upload = { file: { name: 'browser.vab', mimeType: 'application/octet-stream', buffer: fromBrowser } };

  const preview = await request.post(`${installed}/api/v1/backup/restore?dry_run=true`, { multipart: upload });
  expect(preview.status()).toBe(200);
  expect(await preview.json()).toMatchObject({ dry_run: true, added: { ...NOTHING, sessions: 1 }, skipped: NOTHING });
  expect((await (await request.get(`${installed}/api/v1/sessions`)).json()).items).toEqual([]);

  const restored = await request.post(`${installed}/api/v1/backup/restore`, { multipart: upload });
  expect(restored.status()).toBe(200);
  expect(await restored.json()).toMatchObject({ dry_run: false, added: { ...NOTHING, sessions: 1 } });
  const sessions = (await (await request.get(`${installed}/api/v1/sessions`)).json()).items;
  // The browser session has no name, so the installed app names it after the recording.
  expect(sessions.map(session => [session.id, session.label])).toEqual([['take-1', 'take-1.wav']]);
  const audio = await request.get(`${installed}/api/v1/sessions/take-1/audio`);
  // The silent recording is a 44-byte header and 32,000 bytes of samples.
  expect((await audio.body()).length).toBe(32_044);

  const fromInstalled = await request.get(`${installed}/api/v1/backup`);
  expect(fromInstalled.status()).toBe(200);
  const context = await browser.newContext();
  await context.addInitScript(skipFirstRun);
  const fresh = await context.newPage();
  await fresh.goto(`${process.env.E2E_ORIGIN}#settings`);
  await fresh.getByLabel('Backup file').setInputFiles({ name: 'installed.vab', mimeType: 'application/octet-stream', buffer: await fromInstalled.body() });
  await expect(fresh.getByText(/^Imported 1 recording\./)).toBeVisible();
  await context.close();

  const undone = await request.post(`${installed}/api/v1/backup/restore/undo`);
  expect(await undone.json()).toEqual({ removed: { recordings: 1, practice_records: 0, speaker_references: 0 }, kept: [] });
  expect((await (await request.get(`${installed}/api/v1/sessions`)).json()).items).toEqual([]);
});
