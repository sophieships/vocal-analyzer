import { expect, test } from '../fixtures.mjs';
import { applicationCaches } from '../releases.mjs';
import {
  SPEECH_WAV,
  analyze,
  expectSpeechMedian,
  libraryRows,
  openSettings,
  removeRuntime,
  runtimePackage,
} from './studio.mjs';

test('removing the speaker package leaves the analyzer available', async ({ page }) => {
  await page.goto(process.env.E2E_ORIGIN);
  await openSettings(page);
  const runtime = runtimePackage(page);
  await runtime.getByRole('button', { name: 'Install' }).click();
  await expect(runtime.getByRole('status')).toHaveText(/^Installed/);
  await removeRuntime(page);
  await expect(runtime.getByRole('status')).toHaveText('Ready to install');
  expectSpeechMedian(await analyze(page, SPEECH_WAV));
});

test('reloading, browsing and re-analyzing make no runtime requests', async ({ context, page }) => {
  await page.goto(process.env.E2E_ORIGIN);
  expectSpeechMedian(await analyze(page, SPEECH_WAV));
  await openSettings(page);
  const runtime = runtimePackage(page);
  const release = await page.evaluate(async () => (await fetch('/release.json')).json());
  const runtimeFiles = new URL('.', new URL(release.runtimeManifestUrl, process.env.E2E_ORIGIN))
    .href;
  const downloads = [];
  context.on('request', (request) => {
    if (request.url().startsWith(runtimeFiles)) downloads.push(request.url());
  });

  await page.evaluate(() => {
    location.hash = '#recordings';
  });
  await page.reload();
  // The library has listed the saved recording.
  await expect(libraryRows(page)).toHaveCount(1);
  await expect(libraryRows(page).getByRole('button', { name: 'Delete cmu-slt-a0001' })).toHaveCount(
    1
  );
  await openSettings(page);
  await expect(runtime.getByRole('status')).toHaveText('Ready to install');
  expect(downloads).toEqual([]);
  expect(await applicationCaches(page, /^vocal-package-/)).toEqual([]);

  expectSpeechMedian(await analyze(page, SPEECH_WAV));
  expect(downloads).toEqual([]);
});
