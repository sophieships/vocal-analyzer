import { expect, skipFirstRun, test } from './fixtures.mjs';
import { chooseFeminineReference, openInstalledApplication, site } from './releases.mjs';
import {
  SPEECH_WAV,
  analyze,
  expectPlayback,
  expectSpeechMedian,
  libraryRows,
  openSettings,
  recordPlayback,
  repeatedSpeech,
  upload,
} from './runtime/studio.mjs';
import { restoreBackup, skipWithoutFileSystem } from './seed.mjs';

test('a full backup restores the goal’s playable reference and comparison offline', async ({
  page,
  browser,
}) => {
  test.setTimeout(60_000);
  await skipWithoutFileSystem(page, process.env.E2E_ORIGIN);
  await chooseFeminineReference(page);
  const hz = await analyze(page, SPEECH_WAV);
  expectSpeechMedian(hz);
  const reference = libraryRows(page).filter({ hasText: 'cmu-slt-a0001' });
  await reference.getByRole('button', { name: /^More actions/ }).click();
  await page.getByRole('button', { name: 'Set as reference' }).click();
  await expect(reference.getByText('Reference', { exact: true })).toBeVisible();
  const first = await reference.getAttribute('data-session-id');

  // Both uploads lack a microphone identifier. Their different lengths distinguish
  // the reference from the newer recording when Compare plays it back.
  await upload(page, repeatedSpeech(2));
  const take = libraryRows(page).filter({ hasText: 'repeated-speech' });
  await expect(take.getByRole('button', { name: /^More actions/ })).toBeVisible();
  const second = await take.getAttribute('data-session-id');
  async function compare(view, origin) {
    await view.goto(origin + '#recordings/' + second);
    await view.getByRole('button', { name: 'Compare', exact: true }).click();
    await expect(view).toHaveURL(new URL(`#recordings/${first}/vs/${second}`, origin).href);
    const panel = view.locator('#studio-compare');
    await expect(panel.getByRole('heading', { level: 1 })).toContainText('(reference) and');
    await expect(panel.getByText('Recording setup unknown', { exact: true })).toBeVisible();
    const pitch = panel.locator('.va-compare__row[data-metric="pitch"]');
    await expect(pitch.locator('.va-caption')).toContainText(hz + ' Hz');
    await expect(pitch.locator('.va-delta')).toHaveCount(0);
  }
  await compare(page, process.env.E2E_ORIGIN);
  await openSettings(page);
  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export backup' }).click();
  const file = test.info().outputPath('reference.vab');
  await (await download).saveAs(file);

  const fresh = await browser.newContext({ reducedMotion: 'reduce' });
  const server = await site({ dir: process.env.E2E_RELEASE_DIR });
  try {
    await fresh.addInitScript(skipFirstRun);
    await recordPlayback(fresh);
    const other = await fresh.newPage();
    await openInstalledApplication(other, server.url);
    await server.close();
    await restoreBackup(other, server.url, file);
    await other.reload();
    await compare(other, server.url);
    await other
      .getByRole('group', { name: 'Recording to hear' })
      .getByRole('button')
      .first()
      .click();
    await expectPlayback(other);
  } finally {
    await fresh.close();
    await server.close();
  }
});
