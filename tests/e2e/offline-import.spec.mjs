import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { expect, skipFirstRun, test } from './fixtures.mjs';
import { controlled, openInstalledApplication, site } from './releases.mjs';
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
} from './runtime/studio.mjs';
import { restoreBackup, skipWithoutFileSystem } from './seed.mjs';

// A stereo FLAC at 16 kHz exercises the browser decoder, downmix and conversion to
// a mono float WAV. At 30 minutes that WAV still fits the 128 MiB backup limit.
function longSpeech() {
  const file = test.info().outputPath('speech.flac');
  execFileSync('ffmpeg', [
    '-nostdin',
    '-v',
    'error',
    '-stream_loop',
    '-1',
    '-i',
    SPEECH_WAV,
    '-t',
    '1800',
    '-ar',
    '16000',
    '-ac',
    '2',
    '-c:a',
    'flac',
    file,
  ]);
  return file;
}

async function recording(page) {
  const files = await page.evaluate(async () => {
    const directory = await (await navigator.storage.getDirectory()).getDirectoryHandle(
      'vocal-analyzer'
    );
    const audio = [];
    for await (const handle of directory.values()) {
      if (handle.kind !== 'file') continue;
      const file = await handle.getFile();
      const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
      const sha256 = Array.from(new Uint8Array(digest), (b) =>
        b.toString(16).padStart(2, '0')
      ).join('');
      audio.push({ bytes: file.size, sha256 });
    }
    return audio;
  });
  expect(files).toHaveLength(1);
  return files[0];
}

for (const long of process.env.VOCAL_ANALYZER_RUN_LONG_SAVE === '1' ? [false, true] : [false]) {
  test(`offline ${long ? '30-minute FLAC' : 'MP3'} survives backup and playback in a fresh profile`, async ({
    browser,
    browserName,
    headless,
  }) => {
    test.setTimeout(long ? 720_000 : 60_000);
    // WebKit needs a persistent profile for the origin private file system.
    // An empty profile path gives each launch a fresh temporary directory.
    const profile = () =>
      browserName === 'webkit'
        ? browser.browserType().launchPersistentContext('', { headless, reducedMotion: 'reduce' })
        : browser.newContext({ reducedMotion: 'reduce' });
    const original = await profile();
    const restored = await profile();
    const release = { dir: process.env.E2E_RELEASE_DIR };
    const server = await site(release);
    // Persistent WebKit profiles can share files at the same origin.
    const second = await site(release);
    try {
      await original.addInitScript(skipFirstRun);
      const page = await original.newPage();
      await skipWithoutFileSystem(page, server.url);
      const source = long ? longSpeech() : SPEECH_MP3;
      await restored.addInitScript(skipFirstRun);
      await recordPlayback(restored);
      const other = await restored.newPage();
      await controlled(page);
      await openInstalledApplication(other, second.url);
      // Service workers can fetch even when Playwright marks a context offline.
      await server.close();
      await second.close();
      await page.reload();
      const hz = await analyze(page, source, long ? 600_000 : undefined);
      expectSpeechMedian(hz);
      const saved = await recording(page);
      if (long) expect(saved.bytes).toBe(115_200_044);
      else
        expect(saved.sha256).toBe(createHash('sha256').update(readFileSync(source)).digest('hex'));
      await openSettings(page);
      const downloaded = page.waitForEvent('download');
      await page.getByRole('button', { name: 'Export backup' }).click();
      const backup = test.info().outputPath('speech.vab');
      await (await downloaded).saveAs(backup);

      await restoreBackup(other, second.url, backup);
      await other.reload();
      await other.evaluate(() => {
        location.hash = '#recordings';
      });
      await expect(libraryRows(other)).toHaveCount(1);
      expect(await medianPitch(other)).toBe(hz);
      expect(await recording(other)).toEqual(saved);
      await expectPlayback(other, long ? '30:00' : '0:03');
    } finally {
      await original.close();
      await restored.close();
      await server.close();
      await second.close();
    }
  });
}
