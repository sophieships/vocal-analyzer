import AxeBuilder from '@axe-core/playwright';
import { readFileSync } from 'node:fs';
import { expect, test } from './fixtures.mjs';
import { agreeToRuntimeDownload, assembleRelease, openTakeSettings, site } from './releases.mjs';
import { SPEECH_WAV } from './runtime/studio.mjs';
import { backupFile, restoreBackup, SPEECH_REPORT } from './seed.mjs';

test.skip(
  ({ browserName }) => browserName !== 'chromium',
  'The accessibility baseline runs in Chromium'
);
test.use({ baseURL: process.env.E2E_ORIGIN });

async function expectAccessible(page) {
  const { violations } = await new AxeBuilder({ page })
    .options({ rules: { 'target-size': { enabled: true } } })
    .analyze();
  const failures = violations
    .filter(({ impact }) => impact === 'serious' || impact === 'critical')
    .map(({ id, impact, nodes }) => ({
      id,
      impact,
      nodes: nodes.map(({ target, failureSummary }) => ({ target, failureSummary })),
    }));
  expect(failures).toEqual([]);
}

test('Practice has no serious or critical accessibility violations', async ({ page }) => {
  await page.goto('/#practice');
  await expect(page.getByRole('combobox', { name: 'Exercise' })).toBeVisible();
  await expectAccessible(page);
});

test('Settings has no serious or critical accessibility violations', async ({ page }) => {
  await page.goto('/#settings');
  await expect(page.getByRole('group', { name: 'Resonance unit' })).toBeVisible();
  await expectAccessible(page);
});

test('the open Take settings sheet has no serious or critical accessibility violations', async ({
  page,
}) => {
  await page.goto('/#practice');
  await openTakeSettings(page);
  await expectAccessible(page);
});

test('the sheet contains keyboard focus and returns it to the opener on Escape', async ({
  page,
}) => {
  await page.goto('/#practice');
  const opener = page.getByRole('button', { name: 'Take settings', exact: true });
  const start = page.getByRole('button', { name: 'Start', exact: true });
  await expect(opener).toBeVisible();
  await expect(start).toBeEnabled();
  for (
    let tabs = 0;
    tabs < 30 && !(await opener.evaluate((node) => node === document.activeElement));
    tabs++
  ) {
    await page.keyboard.press('Tab');
  }
  await expect(opener).toBeFocused();
  await page.keyboard.press('Enter');
  const sheet = page.getByRole('dialog', { name: 'Take settings' });
  const close = sheet.getByRole('button', { name: 'Close' });
  await start.evaluate((button) => button.focus());
  await expect(close).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(sheet.getByRole('button', { name: 'Guide', exact: true })).toBeFocused();
  for (
    let tabs = 0;
    tabs < 15 && !(await close.evaluate((node) => node === document.activeElement));
    tabs++
  ) {
    await page.keyboard.press('Tab');
    await expect(sheet.locator(':focus')).toHaveCount(1);
  }
  await expect(close).toBeFocused();
  await page.keyboard.press('Shift+Tab');
  await expect(sheet.locator(':focus')).toHaveCount(1);
  await expect(close).not.toBeFocused();
  await page.keyboard.press('Tab');
  await expect(close).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(sheet).toHaveCount(0);
  await expect(opener).toBeFocused();
  await start.focus();
  await expect(start).toBeFocused();
});

test('browser Back dismisses the sheet and restores the background', async ({ page }) => {
  await page.goto('/#settings');
  await page.getByRole('link', { name: 'Practice', exact: true }).click();
  const sheet = await openTakeSettings(page);
  await page.goBack();
  await expect(sheet).toHaveCount(0);
  await expect(page.getByRole('group', { name: 'Resonance unit' })).toBeVisible();
});

test.describe('with a saved analysis', () => {
  let server;
  test.beforeAll(async () => {
    server = await site(await assembleRelease({ pyodide: true }));
  });
  test.afterAll(async () => {
    await server?.close();
  });
  test.beforeEach(async ({ page }) => {
    const file = backupFile(
      [
        {
          id: 'take-1',
          filename: 'take-1.wav',
          label: null,
          timestamp: '2026-10-01T00:00:00Z',
          has_audio: true,
          result: SPEECH_REPORT,
        },
        {
          id: 'take-2',
          filename: 'take-2.wav',
          label: null,
          timestamp: '2026-10-02T00:00:00Z',
          has_audio: false,
          result: SPEECH_REPORT,
        },
      ],
      { audio: readFileSync(SPEECH_WAV) }
    );
    await restoreBackup(page, server.url, file);
  });

  test('Recordings has no serious or critical accessibility violations', async ({ page }) => {
    await page.goto(server.url + '#recordings');
    await expect(page.getByRole('button', { name: /^take-1 / })).toBeVisible();
    await expectAccessible(page);
  });

  test('Progress has no serious or critical accessibility violations', async ({ page }) => {
    await page.goto(server.url + '#progress');
    await expect(page.getByRole('img', { name: /^Pitch trend/ })).toBeVisible();
    await expectAccessible(page);
  });

  test('Analysis has no serious or critical accessibility violations', async ({ page }) => {
    await page.goto(server.url + '#recordings/take-1');
    const seek = page.getByRole('slider', { name: 'Seek within recording' });
    await agreeToRuntimeDownload(page, seek);
    await expect(page.getByRole('button', { name: 'Play', exact: true })).toBeEnabled();
    await expect(seek).toBeEnabled();
    await expect(page.locator('#timeline-canvas')).toBeVisible();
    await expectAccessible(page);
    await seek.press('ArrowRight');
    await expect(seek).toHaveAttribute('aria-valuetext', '0:01 of 0:03');
  });

  test('keyboard seeking moves the timeline by report time without saved audio', async ({
    page,
  }) => {
    await page.goto(server.url + '#recordings/take-2');
    const seek = page.getByRole('slider', { name: 'Seek within recording' });
    await agreeToRuntimeDownload(page, seek);
    await expect(page.locator('#timeline-canvas')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Play', exact: true })).toBeDisabled();
    await expect(seek).toBeEnabled();
    await expect(seek).toHaveAttribute('aria-valuetext', '0:00 of 0:03');
    await seek.press('ArrowRight');
    await expect(seek).toHaveAttribute('aria-valuetext', '0:01 of 0:03');
    await expect(page.locator('#transcript-card .va-trow__word.is-current')).toHaveText('Danger');
    await seek.press('End');
    await expect(seek).toHaveAttribute('aria-valuetext', '0:03 of 0:03');
  });

  test('the document title follows the current view', async ({ page }) => {
    await page.goto(server.url + '#practice');
    await expect(page).toHaveTitle('Practice | Vocal Analyzer');
    await page.getByRole('link', { name: 'Progress', exact: true }).click();
    await expect(page).toHaveTitle('Progress | Vocal Analyzer');
    await page.getByRole('link', { name: 'Settings', exact: true }).click();
    await expect(page).toHaveTitle('Settings | Vocal Analyzer');
    await page.getByRole('link', { name: 'Recordings', exact: true }).click();
    await expect(page).toHaveTitle('Recordings | Vocal Analyzer');
    await page.goto(server.url + '#recordings/take-1');
    await expect(page).toHaveTitle('Analysis | Vocal Analyzer');
    await page.goBack();
    await expect(page).toHaveTitle('Recordings | Vocal Analyzer');
  });
});
