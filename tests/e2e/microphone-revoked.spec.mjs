// Practice when the microphone permission is revoked during a take (#582 row 6). The take runs
// on a release whose fixture runtime has the stand-in Pyodide loader (release-fixture.mjs) and a
// fake microphone, so WebKit skips it.
import { expect, test } from '@playwright/test';
import { fakeMicrophone } from './browsers.mjs';
import { assembleRelease, chooseGoalIfAsked, loggedTakeSeconds, site, startPracticeTake } from './releases.mjs';

test.use({ launchOptions: fakeMicrophone() });

let server;
test.beforeAll(async () => { server = await site(await assembleRelease({ pyodide: true })); });
test.afterAll(async () => { await server?.close(); });

test('revoking it during a take keeps the take recorded so far and releases the microphone', async ({ page, browserName }) => {
  test.skip(browserName === 'webkit', 'Playwright WebKit cannot open the application store and package cache together');
  // A browser ends a capture track when the site loses the microphone permission. Playwright
  // cannot revoke a granted permission from a running capture, so the test ends the tracks
  // the page was given with the same `ended` event.
  await page.addInitScript(() => {
    const request = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
    window.capturedStreams = [];
    navigator.mediaDevices.getUserMedia = async constraints => {
      const stream = await request(constraints);
      window.capturedStreams.push(stream);
      return stream;
    };
  });
  await page.goto(server.url);
  await startPracticeTake(page);
  await expect(page.getByText('Listening…')).toBeVisible();
  await expect.poll(() => loggedTakeSeconds(page)).toBeGreaterThanOrEqual(2);
  await page.evaluate(() => {
    for (const stream of window.capturedStreams) for (const track of stream.getTracks()) track.dispatchEvent(new Event('ended'));
  });
  await expect(page.getByText('Take recap')).toBeVisible();
  await expect(page.getByText('Microphone access ended. The take up to that point was kept — save or discard it.')).toBeVisible();
  expect(await page.evaluate(() => window.capturedStreams.flatMap(stream => stream.getTracks().map(track => track.readyState)))).toEqual(['ended']);
  await page.getByRole('button', { name: 'Discard', exact: true }).click();
  await chooseGoalIfAsked(page);
  await expect(page.getByRole('button', { name: 'Start', exact: true })).toBeEnabled();
});
