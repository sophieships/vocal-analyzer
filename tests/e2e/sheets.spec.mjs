import { expect, test } from './fixtures.mjs';
import { startInstalledApp } from './installed-app.mjs';

let app;
test.beforeAll(async () => { app = await startInstalledApp(); });
test.afterAll(async () => { await app?.close(); });

test.use({ hasTouch: true });
test.beforeEach(async ({ page }) => {
  await page.goto(app.origin + '/#recordings');
  await page.getByRole('button', { name: 'Open sample recording' }).click();
  await expect(page.getByRole('button', { name: 'Explain pitch', exact: true })).toBeVisible();
});

test('Tab keeps page controls out of reach until Escape returns focus to the opener', async ({ page }) => {
  await page.goto(app.origin + '/#recordings');
  const opener = page.locator('.va-library .va-row__delete');
  await opener.click();
  const sheet = page.getByRole('dialog', { name: 'Delete this recording?' });
  const cancel = sheet.getByRole('button', { name: 'Cancel', exact: true });
  await expect(cancel).toBeFocused();
  await opener.evaluate(button => button.focus());
  await expect(cancel).toBeFocused();

  for (const key of ['Tab', 'Tab', 'Shift+Tab', 'Shift+Tab']) {
    await page.keyboard.press(key);
    expect(await sheet.evaluate(dialog => {
      const { activeElement, body } = dialog.ownerDocument;
      return activeElement === body || dialog.contains(activeElement);
    })).toBe(true);
  }

  await cancel.focus();
  await page.keyboard.press('Escape');
  await expect(sheet).toHaveCount(0);
  await expect(opener).toBeFocused();
});

test('a tap on the panel keeps the explain sheet open and a backdrop tap dismisses it', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const opener = page.locator('#studio-top').getByRole('button', { name: 'Explain pitch', exact: true });
  await opener.tap();
  const sheet = page.getByRole('dialog');
  await expect(sheet).toBeVisible();
  await expect(sheet.getByRole('link', { name: /Read more about/ })).toBeFocused();
  const { x, y } = await sheet.boundingBox();
  await page.touchscreen.tap(x + 4, y + 40);
  await expect(sheet).toBeVisible();
  await page.touchscreen.tap(8, 8);
  await expect(sheet).toHaveCount(0);
  await expect(opener).toBeFocused();
});
