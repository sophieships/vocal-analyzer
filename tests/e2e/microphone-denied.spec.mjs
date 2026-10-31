// Practice when the browser refuses the microphone, as after the user denies the permission
// prompt (#582 row 6; SYSTEM-STATES.md §4 "Microphone"). The release's fixture runtime has the stand-in Pyodide loader
// (release-fixture.mjs). WebKit skips: Playwright's WebKit has no fake microphone.
import { expect, test } from './fixtures.mjs';
import { deniedMicrophone } from './browsers.mjs';
import { assembleRelease, loggedTakeSeconds, site, startPracticeTake } from './releases.mjs';

test.use({ launchOptions: deniedMicrophone() });

let server;
test.beforeAll(async () => { server = await site(await assembleRelease({ pyodide: true })); });
test.afterAll(async () => { await server?.close(); });

test('Start shows the steps to allow it, records nothing and offers Try again', async ({ page, browserName }) => {
  test.skip(browserName === 'webkit', 'Playwright WebKit has no fake microphone');
  await page.goto(server.url);
  await startPracticeTake(page);
  // Chromium's refusing stand-in prompt leaves the permission unasked, so Practice explains the
  // microphone first; Firefox reports it blocked and asks nothing.
  if (browserName === 'chromium') {
    await page.getByRole('dialog', { name: 'Allow microphone' }).getByRole('button', { name: 'Allow microphone' }).click();
  }
  const blocked = page.getByRole('status').filter({ hasText: 'Your browser blocked the microphone' });
  await expect(blocked).toBeFocused();
  const browser = browserName === 'firefox' ? 'Firefox' : 'Chrome or Edge';
  await expect(page.getByRole('heading', { name: `Allow the microphone in ${browser}` })).toBeVisible();
  await page.getByRole('button', { name: 'Steps for another browser', exact: true }).click();
  await expect(page.getByRole('combobox', { name: 'Browser', exact: true })).toBeFocused();
  await expect(page.getByRole('link', { name: 'Upload a recording instead' })).toHaveAttribute('href', '#recordings');
  await expect(page.getByRole('button', { name: 'Try again', exact: true }).first()).toBeEnabled();
  await expect(page.getByRole('button', { name: 'Stop', exact: true })).toBeHidden();
  await expect(page.getByRole('region', { name: 'Take recap' })).toBeHidden();
  expect(await loggedTakeSeconds(page)).toBe(0);
});
