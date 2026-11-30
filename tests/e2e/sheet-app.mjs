import { fileURLToPath } from 'node:url';
import { expect, test } from './fixtures.mjs';
import { startInstalledApp } from './installed-app.mjs';
import { bundleModule } from '../web_golden/module-entry.mjs';

// One installed app and one bundled sheet probe per spec file that calls useSheetApp().
let app;
let probe;

export function useSheetApp() {
  test.beforeAll(async () => {
    app = await startInstalledApp();
    probe = await bundleModule('tests/e2e/sheet-probe.mjs');
  });
  test.afterAll(async () => {
    await app?.close();
  });

  test.use({ hasTouch: true, viewport: { width: 1280, height: 800 } });
}

export const appOrigin = () => app.origin;

export const pitch = (page) =>
  page.locator('#studio-top').getByRole('button', { name: 'Explain pitch', exact: true });
export const sampleRow = (page) =>
  page.locator('.va-library [data-session-id="sample"] .va-row__main');

export function dragFile(page, type) {
  return page.evaluate((type) => {
    const transfer = new DataTransfer();
    transfer.items.add(new File(['test'], 'unsupported.txt', { type: 'text/plain' }));
    const event = new DragEvent(type, { dataTransfer: transfer, bubbles: true, cancelable: true });
    document.dispatchEvent(event);
    return event.defaultPrevented;
  }, type);
}

export async function openSample(page) {
  await page.goto(appOrigin() + '/#recordings');
  await page.getByRole('button', { name: 'Open sample recording' }).click();
  await expect(pitch(page)).toBeVisible();
  await expect(sampleRow(page)).toBeVisible();
  await page.evaluate(() => document.fonts.ready.then(() => {}));
}

export async function openProbe(page) {
  await page.route(/\/assets\/index-[\w-]+\.js$/, (route) =>
    route.fulfill({ contentType: 'text/javascript', body: probe })
  );
  for (const asset of ['reading.json', 'sample.wav']) {
    const path = fileURLToPath(new URL('../../web/app/sample/' + asset, import.meta.url));
    await page.route('**/sample/' + asset, (route) => route.fulfill({ path }));
  }
  await openSample(page);
}
