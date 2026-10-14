// Practice when the browser refuses the microphone, as after the user denies the permission
// prompt (#582 row 6). The release's fixture runtime has the stand-in Pyodide loader
// (release-fixture.mjs). WebKit skips: Playwright's WebKit has no fake microphone.
import { expect, test } from '@playwright/test';
import { deniedMicrophone } from './browsers.mjs';
import { assembleRelease, loggedTakeSeconds, site, startPracticeTake } from './releases.mjs';

test.use({ launchOptions: deniedMicrophone() });

let server;
test.beforeAll(async () => { server = await site(await assembleRelease({ pyodide: true })); });
test.afterAll(async () => { await server?.close(); });

test('Start reports the denial, records nothing and leaves Start available', async ({ page, browserName }) => {
  test.skip(browserName === 'webkit', 'Playwright WebKit has no fake microphone');
  await page.goto(server.url);
  await startPracticeTake(page);
  await expect(page.getByText('Microphone permission was denied.')).toBeVisible();
  const start = page.getByRole('button', { name: 'Start', exact: true });
  await expect(start).toBeEnabled();
  await expect(page.getByText('Listening…')).toBeHidden();
  await expect(page.getByText('Take recap')).toBeHidden();
  expect(await loggedTakeSeconds(page)).toBe(0);
});
