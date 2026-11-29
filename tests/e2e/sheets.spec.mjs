import { fileURLToPath } from 'node:url';
import { expect, test } from './fixtures.mjs';
import { startInstalledApp } from './installed-app.mjs';
import { bundleModule } from '../web_golden/module-entry.mjs';

let app;
let probe;
test.beforeAll(async () => {
  app = await startInstalledApp();
  probe = await bundleModule({ contents: `
    import './web/app/main';
    import { showAppError } from './web/app/components/app-error-notice';
    import { openSheet } from './web/app/components/sheet';
    import { confirmSheet } from './web/app/components/confirm-sheet';
    import { confirmRuntimeDownload } from './web/app/runtime-consent';
    import { installDevice } from './web/app/application/bootstrap';
    import { studioNotices } from './web/app/studio/studio-notices';
    import { pendingDeletes } from './web/app/pending-deletes';
    window.sheetProbe = { showAppError, openSheet, confirmSheet, confirmRuntimeDownload, installDevice, studioNotices, pendingDeletes };
  ` });
});
test.afterAll(async () => { await app?.close(); });

test.use({ hasTouch: true, viewport: { width: 1280, height: 800 } });

const pitch = page => page.locator('#studio-top').getByRole('button', { name: 'Explain pitch', exact: true });
const sampleRow = page => page.locator('.va-library [data-session-id="sample"] .va-row__main');

async function openSample(page) {
  await page.goto(app.origin + '/#recordings');
  await page.getByRole('button', { name: 'Open sample recording' }).click();
  await expect(pitch(page)).toBeVisible();
  await expect(sampleRow(page)).toBeVisible();
  await page.evaluate(() => document.fonts.ready.then(() => {}));
}

async function openProbe(page) {
  await page.route(/\/assets\/index-[\w-]+\.js$/, route => route.fulfill({ contentType: 'text/javascript', body: probe }));
  for (const asset of ['reading.json', 'sample.wav']) {
    const path = fileURLToPath(new URL('../../web/app/sample/' + asset, import.meta.url));
    await page.route('**/sample/' + asset, route => route.fulfill({ path }));
  }
  await openSample(page);
}

test('the centered delete prompt wraps Tab in both directions and Escape returns to the opener', async ({ page }) => {
  await openSample(page);
  await page.goto(app.origin + '/#recordings');
  const opener = page.locator('.va-library .va-row__delete');
  await opener.click();
  const sheet = page.getByRole('dialog', { name: 'Delete this recording?' });
  const cancel = sheet.getByRole('button', { name: 'Cancel', exact: true });
  const remove = sheet.getByRole('button', { name: 'Delete', exact: true });
  await expect(cancel).toBeFocused();
  const { x, y, width, height } = await sheet.boundingBox();
  expect({ x, width }).toEqual({ x: 420, width: 440 });
  expect(height).toBeGreaterThanOrEqual(145);
  expect(height).toBeLessThanOrEqual(220);
  expect(y + height / 2).toBeCloseTo(400, 0);

  await opener.evaluate(button => button.focus());
  await expect(cancel).toBeFocused();
  for (const [key, target] of [['Shift+Tab', remove], ['Tab', cancel], ['Tab', remove], ['Shift+Tab', cancel]]) {
    await page.keyboard.press(key);
    await expect(target).toBeFocused();
  }

  await page.keyboard.press('Escape');
  await expect(sheet).toHaveCount(0);
  await expect(opener).toBeFocused();
});

test('the Explain popover fits below the pitch row on desktop', async ({ page }) => {
  await openSample(page);
  await pitch(page).click();
  const sheet = page.getByRole('dialog', { name: 'Pitch' });
  await expect(sheet).toBeVisible();
  const { x, y, width, height } = await sheet.boundingBox();
  expect(width).toBeCloseTo(360, 0);
  expect(x).toBeGreaterThanOrEqual(625);
  expect(x).toBeLessThanOrEqual(745);
  expect(y).toBeGreaterThanOrEqual(250);
  expect(y).toBeLessThanOrEqual(335);
  expect(height).toBeGreaterThanOrEqual(230);
  expect(height).toBeLessThanOrEqual(340);
  await expect(sheet.locator('.va-sheet__handle')).toBeHidden();
});

test('the phone sheet sits at the bottom and only the backdrop tap dismisses it', async ({ page }) => {
  await openSample(page);
  await page.setViewportSize({ width: 390, height: 844 });
  const opener = pitch(page);
  await opener.tap();
  const sheet = page.getByRole('dialog', { name: 'Pitch' });
  await expect(sheet.getByRole('link', { name: /Read more about/ })).toBeFocused();
  const { x, y, width, height } = await sheet.boundingBox();
  expect({ x, width }).toEqual({ x: 0, width: 390 });
  expect(y + height).toBeCloseTo(844, 0);
  expect(height).toBeGreaterThanOrEqual(225);
  expect(height).toBeLessThanOrEqual(365);
  await expect(sheet.locator('.va-sheet__handle')).toBeVisible();

  await page.touchscreen.tap(x + 4, y + 40);
  await expect(sheet).toBeVisible();
  await page.touchscreen.tap(8, 8);
  await expect(sheet).toHaveCount(0);
  await expect(opener).toBeFocused();
});

test('a popover uses the side with room and falls back when neither side fits', async ({ page }) => {
  await openProbe(page);
  for (const height of [350, 540]) {
    await page.evaluate(height => {
      const opener = document.createElement('button');
      opener.textContent = 'Anchor';
      opener.style.cssText = 'position: fixed; top: 440px; left: 200px; width: 80px; height: 28px;';
      document.body.append(opener);
      const content = document.createElement('div');
      content.style.height = height + 'px';
      window.geometrySheet = window.sheetProbe.openSheet({ label: 'Panel sizing', opener, content: [content] });
    }, height);
    const sheet = page.getByRole('dialog', { name: 'Panel sizing' });
    const box = await sheet.boundingBox();
    if (height === 350) {
      expect(box.x).toBeCloseTo(200, 0);
      expect(box.width).toBeCloseTo(360, 0);
      expect(box.y + box.height).toBeCloseTo(432, 0);
      expect(box.height).toBeGreaterThanOrEqual(370);
      expect(box.height).toBeLessThanOrEqual(390);
    } else {
      expect(box.x).toBeCloseTo(0, 0);
      expect(box.width).toBeCloseTo(1280, 0);
      expect(box.y + box.height).toBeCloseTo(800, 0);
      expect(box.height).toBeGreaterThanOrEqual(550);
      expect(box.height).toBeLessThanOrEqual(630);
    }
    await page.evaluate(() => window.geometrySheet.close());
  }
});

test('navigation closes stacked sheets once, cancels decisions and focuses the library row', async ({ page }) => {
  await openProbe(page);
  await page.evaluate(() => {
    const { openSheet, confirmSheet, installDevice, confirmRuntimeDownload } = window.sheetProbe;
    const opener = document.querySelector('#studio-top .va-explain');
    window.closeCounts = [0, 0];
    for (const [index, label] of ['First sheet', 'Second sheet'].entries()) {
      const control = document.createElement('button');
      control.textContent = label;
      openSheet({ label, opener: index === 0 ? opener : document.activeElement,
        content: [control], onClose: () => { window.closeCounts[index] += 1; } });
    }
    window.confirmAnswer = confirmSheet({ title: 'Confirm the change?', body: 'Apply the change.', confirmLabel: 'Apply' }, opener);
    installDevice({ runtimeDownloadSize: async () => 16000000, earlierRuntimeStored: async () => false });
    window.consentAnswer = confirmRuntimeDownload(() => {});
    window.openerFocuses = 0;
    opener.addEventListener('focus', () => { window.openerFocuses += 1; });
  });
  await expect(page.getByRole('dialog', { name: 'Download the analyzer once?' })).toBeVisible();
  await expect(page.locator('dialog[open]')).toHaveCount(4);
  await page.goBack();
  await expect(page).toHaveURL(/#recordings$/);
  await expect(page.locator('dialog[open]')).toHaveCount(0);
  await expect(sampleRow(page)).toBeFocused();
  expect(await page.evaluate(async () => ({
    counts: window.closeCounts, confirmed: await window.confirmAnswer, consented: await window.consentAnswer,
    openerFocuses: window.openerFocuses,
  }))).toEqual({ counts: [1, 1], confirmed: false, consented: false, openerFocuses: 0 });
});

test('removing an open panel settles once and returns focus to its connected opener', async ({ page }) => {
  await openProbe(page);
  await page.evaluate(() => {
    window.closeCount = 0;
    const button = document.createElement('button');
    button.textContent = 'First action';
    window.removedSheet = window.sheetProbe.openSheet({
      label: 'Remove this sheet', opener: document.querySelector('#studio-top .va-explain'),
      content: [button], onClose: () => { window.closeCount += 1; },
    });
  });
  await expect(page.getByRole('button', { name: 'First action' })).toBeFocused();
  await page.evaluate(() => window.removedSheet.panel.remove());
  await expect(pitch(page)).toBeFocused();
  expect(await page.evaluate(() => {
    window.removedSheet.close();
    return { count: window.closeCount, open: window.removedSheet.panel.open };
  })).toEqual({ count: 1, open: false });
});

test('Tab skips hidden controls and reaches an editable textarea', async ({ page }) => {
  await openProbe(page);
  await page.evaluate(() => {
    const save = document.createElement('button');
    save.textContent = 'Save';
    const hidden = document.createElement('div');
    hidden.hidden = true;
    hidden.append(document.createElement('input'));
    const notes = document.createElement('textarea');
    notes.setAttribute('aria-label', 'Notes');
    window.sheetProbe.openSheet({
      label: 'Edit notes', opener: document.querySelector('#studio-top .va-explain'), content: [save, hidden, notes],
    });
  });
  const sheet = page.getByRole('dialog', { name: 'Edit notes' });
  const save = sheet.getByRole('button', { name: 'Save' });
  await expect(save).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(sheet.getByRole('textbox', { name: 'Notes' })).toBeFocused();
  await page.keyboard.type('Keep this take.');
  await expect(sheet.getByRole('textbox', { name: 'Notes' })).toHaveValue('Keep this take.');
  await page.keyboard.press('Tab');
  await expect(save).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(pitch(page)).toBeFocused();
});

test('browser Back closes a sheet in All measurements and focuses the reading', async ({ page }) => {
  await openSample(page);
  const open = page.getByRole('button', { name: 'All measurements', exact: true });
  await open.press('Enter');
  const measurements = page.getByRole('region', { name: 'All measurements' });
  await measurements.getByRole('button', { name: 'Explain pitch', exact: true }).click();
  const sheet = page.getByRole('dialog', { name: 'Pitch' });
  await expect(sheet).toBeVisible();

  await page.goBack();
  await expect(sheet).toHaveCount(0);
  await expect(measurements).toBeHidden();
  await expect(open).toBeFocused();
});

test('a Recordings notice and Undo take keyboard focus inside a sheet and return to the page', async ({ page }) => {
  await openProbe(page);
  await pitch(page).click();
  const sheet = page.getByRole('dialog', { name: 'Pitch' });
  await page.evaluate(() => {
    window.sheetProbe.studioNotices(document.querySelector('#studio-notices'), {
      retry() {}, remove() {}, cancel() {},
    }).warn('One file skipped', 'Only audio files can be analyzed.');
    window.sheetProbe.pendingDeletes.defer({
      keys: ['sheet-notice-test'], label: 'Test recording',
      hide() {}, restore() {}, commit: async () => {},
    });
  });
  const notice = sheet.getByRole('status').filter({ hasText: 'One file skipped' });
  const dismiss = notice.getByRole('button', { name: 'Dismiss' });
  await page.keyboard.press('Tab');
  await expect(dismiss).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(sheet.getByRole('button', { name: 'Undo', exact: true })).toBeFocused();
  await page.keyboard.press('Escape');
  const pageNotice = page.locator('#studio-notices').getByRole('status').filter({ hasText: 'One file skipped' });
  await expect(pageNotice).toBeVisible();
  await expect(page.locator('body > .va-undo').getByRole('button', { name: 'Undo', exact: true })).toBeVisible();
  await expect(dismiss).toHaveCount(0);
  await pageNotice.getByRole('button', { name: 'Dismiss' }).click();
  await expect(pageNotice).toHaveCount(0);
});

test('an app error is announced in the sheet, focuses Dismiss and returns below the page header', async ({ page }) => {
  await openProbe(page);
  await pitch(page).click();
  const sheet = page.getByRole('dialog', { name: 'Pitch' });
  await page.evaluate(() => {
    window.sheetProbe.showAppError('Could not save the recording', 'Try again from Recordings.');
  });
  await expect(page.getByRole('alert')).toHaveCount(1);
  const alert = sheet.getByRole('alert');
  await expect(alert).toMatchAriaSnapshot(`
    - alert:
      - paragraph: Could not save the recording
      - paragraph: Try again from Recordings.
      - button "Dismiss"
  `);
  await expect(alert.getByRole('button', { name: 'Dismiss' })).toBeFocused();

  await page.keyboard.press('Escape');
  await expect(sheet).toHaveCount(0);
  await expect(page.getByRole('alert')).toHaveCount(1);
  await expect(page.locator('body > header + #app-error-notice').getByRole('alert')).toContainText('Could not save the recording');
});

test('a sheet blocks the file-drop overlay and cancels file drops', async ({ page }) => {
  await openSample(page);
  await pitch(page).click();
  const drag = type => page.evaluate(type => {
    const transfer = new DataTransfer();
    transfer.items.add(new File(['test'], 'unsupported.txt', { type: 'text/plain' }));
    const event = new DragEvent(type, { dataTransfer: transfer, bubbles: true, cancelable: true });
    document.dispatchEvent(event);
    return event.defaultPrevented;
  }, type);
  const overlay = page.locator('#drop-overlay');
  const warning = page.getByText('unsupported.txt cannot be analyzed', { exact: true });
  expect(await drag('dragover')).toBe(true);
  await expect(overlay).not.toHaveClass(/active/);
  expect(await drag('drop')).toBe(true);
  await expect(page.getByRole('dialog', { name: 'Pitch' })).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(warning).toHaveCount(0);
  expect(await drag('dragover')).toBe(true);
  await expect(overlay).toHaveClass(/active/);
  expect(await drag('drop')).toBe(true);
  await expect(warning).toBeVisible();
});
