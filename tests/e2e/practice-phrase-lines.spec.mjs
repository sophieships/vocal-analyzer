import { expect, test } from './fixtures.mjs';
import { fakeMicrophone, playTone } from './browsers.mjs';
import { agreeToRuntimeDownload, assembleRelease, site, takeLogged } from './releases.mjs';
import { startInstalledApp } from './installed-app.mjs';
import { skipWithoutFileSystem } from './seed.mjs';

test.use({ launchOptions: fakeMicrophone(), viewport: { width: 390, height: 844 } });

let server;
test.beforeAll(async () => {
  server = await site(await assembleRelease({ pyodide: true }));
});
test.afterAll(async () => {
  await server?.close();
});

async function enlargeText(page, size, theme) {
  await page.evaluate(
    ({ size, theme }) => {
      document.documentElement.style.fontSize = `${size}%`;
      document.documentElement.dataset.theme = theme;
    },
    { size, theme }
  );
}

for (const build of ['browser', 'installed']) {
  test(`${build} shows and saves a three-sentence custom passage`, async ({
    page,
    context,
    browserName,
  }) => {
    test.skip(browserName === 'webkit', 'Playwright WebKit has no fake microphone');
    test.setTimeout(90_000);
    await playTone(context, [[200, 1]]);
    const app = build === 'installed' ? await startInstalledApp() : null;
    try {
      const origin = app?.origin ?? server.url;
      await page.goto(`${origin}#settings`);
      await page.getByRole('button', { name: /^Analysis defaults/ }).click();
      const choice = page.getByLabel('Reading passage', { exact: true });
      const editor = page.getByLabel('Custom passage text');
      const setting = choice.locator('xpath=ancestor::div[contains(@class,"va-setting--stacked")]');
      const saved = setting.getByRole('status');
      await choice.selectOption('custom');
      await expect(saved).toHaveText('Saved');
      await editor.fill('The bus is here. Is this our stop? Let’s go!');
      await editor.press('Tab');
      await expect(saved).toHaveText('Saved');
      await choice.selectOption('standard');
      await expect(saved).toHaveText('Saved');
      await page.reload();
      await page.getByRole('button', { name: /^Analysis defaults/ }).click();
      await expect(choice).toHaveValue('standard');
      await choice.selectOption('custom');
      await expect(editor).toHaveValue('The bus is here. Is this our stop? Let’s go!');
      await expect(saved).toHaveText('Saved');

      await page.evaluate(() => {
        location.hash = 'practice';
      });
      await page.getByLabel('Exercise', { exact: true }).selectOption('phrase-read');
      const passage = page.getByRole('region', { name: 'Custom passage' });
      const next = passage.getByRole('button', { name: 'Next', exact: true });
      await expect(passage.getByText('Line 1 of 3')).toBeVisible();
      await expect(passage.getByText('The bus is here.')).toBeVisible();
      const stop = page.getByRole('button', { name: 'Stop', exact: true });
      await page.getByRole('button', { name: 'Start', exact: true }).click();
      await takeLogged(page);
      await expect(passage.getByText('Line 1 of 3')).toBeVisible();
      await next.click();
      await expect(passage.getByText('Line 2 of 3')).toBeVisible();
      await expect(passage.getByText('Is this our stop?')).toBeVisible();
      await next.click();
      await expect(passage.getByText('Line 3 of 3')).toBeVisible();
      await expect(passage.getByText('Let’s go!')).toBeVisible();
      await stop.click();
      await page.getByRole('button', { name: 'Save and analyze', exact: true }).click();
      // Saving analyzes the take, so the browser build without the analyzer asks first.
      await agreeToRuntimeDownload(
        page,
        page
          .locator('#practice-view')
          .getByRole('button', { name: 'Open in Recordings', exact: true })
      );

      await expect
        .poll(async () => {
          if (app) {
            const response = await page.request.get(`${origin}/api/v1/practice-records`);
            return (await response.json()).items[0];
          }
          return page.evaluate(async () => {
            const done = (request) =>
              new Promise((resolve, reject) => {
                request.onsuccess = () => resolve(request.result);
                request.onerror = () => reject(request.error);
              });
            const db = await done(indexedDB.open('vocal-analyzer'));
            try {
              const settings = db.transaction('settings').objectStore('settings');
              return (await done(settings.getAll())).find(
                (row) => row?.exercise_id === 'phrase-read'
              );
            } finally {
              db.close();
            }
          });
        })
        .toMatchObject({
          phrase_text: 'The bus is here.\nIs this our stop?\nLet’s go!',
          context: { supplied: { passage_id: expect.stringMatching(/^custom-[0-9a-f]{16}$/) } },
        });
    } finally {
      await app?.close();
    }
  });
}

test('a 13-second reading in Blind keeps the line at 390 px and 200% text with keyboard controls', async ({
  page,
  context,
  browserName,
}) => {
  test.skip(browserName === 'webkit', 'Playwright WebKit has no fake microphone');
  test.setTimeout(60_000);
  await playTone(context, [[200, 1]]);
  await page.goto(`${server.url}#practice`);
  await page.getByRole('button', { name: 'Take settings', exact: true }).press('Enter');
  const settings = page.getByRole('dialog', { name: 'Take settings' });
  const blind = settings
    .getByRole('group', { name: 'Feedback' })
    .getByRole('button', { name: 'Blind' });
  await blind.press('Enter');
  await expect(blind).toHaveAttribute('aria-pressed', 'true');
  await settings.getByRole('button', { name: 'Close', exact: true }).press('Enter');
  await expect(settings).toBeHidden();
  await enlargeText(page, 200, 'light');
  const picker = page.getByRole('combobox', { name: 'Exercise', exact: true });
  await picker.selectOption({ label: 'Phrase, read a line' });
  await picker.focus();
  const passage = page.getByRole('region', { name: 'Standard passage' });
  const previous = passage.getByRole('button', { name: 'Previous', exact: true });
  const next = passage.getByRole('button', { name: 'Next', exact: true });
  for (
    let i = 0;
    i < 20 && !(await previous.evaluate((node) => node === document.activeElement));
    i++
  )
    await page.keyboard.press('Tab');
  await expect(previous).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(next).toBeFocused();
  for (let i = 0; i < 3; i++) await page.keyboard.press('Enter');
  const longLine = passage.getByText(
    'Then I sat down on a bench in the sunshine and watched the shoppers pass.'
  );
  await expect(longLine).toBeVisible();
  await expect(longLine).toBeInViewport();
  await expect(longLine).toHaveCSS('font-size', '36px');
  const start = page.getByRole('button', { name: 'Start', exact: true });
  const stop = page.getByRole('button', { name: 'Stop', exact: true });
  await start.press('Enter');
  await agreeToRuntimeDownload(page, stop, (agree) => agree.press('Enter'));
  await expect(stop).toBeEnabled();
  await takeLogged(page, 13);
  await expect(longLine).toBeVisible();
  await expect(page.locator('.gauge-zone')).toBeHidden();
  await previous.focus();
  await page.keyboard.press('Tab');
  await expect(next).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(passage.getByText('Should we go back next week?')).toBeVisible();
  await page.keyboard.press('Shift+Tab');
  await expect(previous).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(longLine).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
  await stop.press('Enter');
  await expect(page.getByRole('region', { name: 'Take recap' })).toBeVisible();
});

for (const size of [125, 200]) {
  for (const theme of ['light', 'dark']) {
    test(`Pitch stair labels stay on their steps at ${size}% text in ${theme}`, async ({
      page,
    }) => {
      await skipWithoutFileSystem(page, `${server.url}#practice`);
      await page
        .getByRole('combobox', { name: 'Exercise', exact: true })
        .selectOption('pitch-stair');
      const steps = page.getByRole('list', { name: 'Pitch stair steps' });
      await expect(steps.getByRole('listitem')).toHaveText([
        'Call (low)',
        'me (mid)',
        'when (high)',
        "you're (mid)",
        'home (low)',
      ]);
      const labels = steps.locator('.va-stair-syllables__label');
      const defaultSize = await labels
        .first()
        .evaluate((label) => parseFloat(getComputedStyle(label).fontSize));
      await enlargeText(page, size, theme);
      await expect(labels.first()).toHaveCSS('font-size', `${(defaultSize * size) / 100}px`);
      await page.evaluate(() => document.fonts.ready);
      const boxes = await labels.evaluateAll((nodes) =>
        nodes.map((label) => label.getBoundingClientRect().toJSON())
      );
      const plot = await page.locator('.va-contour-strip__plot').boundingBox();
      expect(plot).not.toBeNull();
      for (const [i, label] of boxes.entries()) {
        expect(label.width).toBeGreaterThan(0);
        expect(label.height).toBeGreaterThan(0);
        expect((label.left + label.right) / 2).toBeGreaterThan(plot.x + (i / 5) * plot.width);
        expect((label.left + label.right) / 2).toBeLessThan(plot.x + ((i + 0.85) / 5) * plot.width);
        for (const other of boxes.slice(i + 1)) {
          const overlapX = Math.min(label.right, other.right) - Math.max(label.left, other.left);
          const overlapY = Math.min(label.bottom, other.bottom) - Math.max(label.top, other.top);
          expect(Math.max(0, overlapX) * Math.max(0, overlapY)).toBe(0);
        }
      }
    });
  }
}
