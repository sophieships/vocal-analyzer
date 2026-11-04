// Practice when the microphone permission is revoked during a take (#582 row 6). The take runs
// on a release whose fixture runtime has the stand-in Pyodide loader (release-fixture.mjs) and a
// fake microphone, so WebKit skips it.
import { expect, test } from './fixtures.mjs';
import { fakeMicrophone } from './browsers.mjs';
import { assembleRelease, loggedTakeSeconds, site, startPracticeTake } from './releases.mjs';

test.use({ launchOptions: fakeMicrophone() });

// Seconds of audio in each recording file of the application store, from each WAV header's byte
// rate and the bytes after the 44-byte header.
const recordingSeconds = page => page.evaluate(async () => {
  const directory = await (await navigator.storage.getDirectory()).getDirectoryHandle('vocal-analyzer');
  const seconds = [];
  for await (const handle of directory.values()) {
    if (handle.kind !== 'file') continue;
    const file = await handle.getFile();
    const header = new DataView(await file.slice(0, 44).arrayBuffer());
    seconds.push((file.size - 44) / header.getUint32(28, true));
  }
  return seconds;
});

let server;
test.beforeAll(async () => { server = await site(await assembleRelease({ pyodide: true, voiced: true })); });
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
  await expect(page.getByRole('button', { name: 'Stop', exact: true })).toBeVisible();
  await expect.poll(() => loggedTakeSeconds(page)).toBeGreaterThanOrEqual(2);
  await page.evaluate(() => {
    for (const stream of window.capturedStreams) for (const track of stream.getTracks()) track.dispatchEvent(new Event('ended'));
  });
  // The error notice takes focus with the take kept behind it; Review the take opens the recap.
  const ended = page.getByRole('alert').filter({ hasText: 'Microphone access ended.' });
  await expect(ended).toBeFocused();
  await expect(ended).toContainText('The take up to that point was kept. Review it, then save or discard it.');
  await expect(page.getByRole('region', { name: 'Take recap' })).toBeHidden();
  // Every stream the page opened, the idle level's and the take's, has let go of the microphone.
  const states = await page.evaluate(() => window.capturedStreams.flatMap(stream => stream.getTracks().map(track => track.readyState)));
  expect(states.length).toBeGreaterThanOrEqual(1);
  expect(new Set(states)).toEqual(new Set(['ended']));
  // The take log held at least two seconds before the tracks ended, and the saved file keeps them.
  const saved = await recordingSeconds(page);
  expect(saved).toHaveLength(1);
  expect(saved[0]).toBeGreaterThanOrEqual(2);
  await ended.getByRole('button', { name: 'Review the take', exact: true }).click();
  await expect(page.getByRole('region', { name: 'Take recap' })).toBeVisible();
  await expect(ended).toBeHidden();
  await page.getByRole('button', { name: 'Discard', exact: true }).click();
  await page.getByRole('button', { name: 'Discard the take', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Start', exact: true })).toBeEnabled();
});
