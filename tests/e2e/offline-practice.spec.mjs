// Practice live capture with the network off, once the runtime package is installed. Live
// capture runs the application's WebAssembly analyzer; the browsers supply a fake microphone.
import { test } from './fixtures.mjs';
import { fakeMicrophone } from './browsers.mjs';
import {
  assembleRelease,
  controlled,
  expect,
  loggedTakeSeconds,
  openInstalledApplication,
  site,
  startPracticeTake,
  takeLogged,
} from './releases.mjs';

test.use({ launchOptions: fakeMicrophone() });

// Assembling a release takes as long as the runner's load makes it, so it runs before the test's
// own time starts.
let assembled;
test.beforeAll(async ({ browserName }) => {
  if (browserName !== 'webkit') assembled = await assembleRelease({ pyodide: true });
});

test('after the runtime is installed, Practice live capture starts with the network off', async ({
  page,
  browserName,
}) => {
  test.skip(
    browserName === 'webkit',
    'Playwright WebKit cannot open the application store and package cache together'
  );
  const { release, dir } = assembled;
  const server = await site({ dir });
  try {
    await openInstalledApplication(page, server.url);
    // The first take installs the runtime package. It records past one second whatever the
    // runner's load, so it is always kept and then discarded.
    await startPracticeTake(page);
    await expect(page.getByRole('button', { name: 'Stop', exact: true })).toBeVisible();
    await expect
      .poll(() =>
        page.evaluate(
          async (id) =>
            (await fetch(`/runtime-packages/${encodeURIComponent(id)}/manifest.json`)).ok,
          release.runtimeId
        )
      )
      .toBe(true);
    await takeLogged(page);
    await page.getByRole('button', { name: 'Stop' }).click();
    await expect(page.getByRole('region', { name: 'Take recap' })).toBeVisible();
    await page.getByRole('button', { name: 'Discard', exact: true }).click();
    await page.getByRole('button', { name: 'Discard the take', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Start' })).toBeEnabled();
    // The second take's length is read from the take log, so the first take's log must be gone.
    await expect.poll(() => loggedTakeSeconds(page)).toBe(0);
    await server.close();
    // The release's runtime on the network is unreachable: neither the closed server nor the HTTP
    // cache answers. The HTTP cache holds it only if the page loaded the runtime from there.
    expect(
      await page.evaluate(
        (url) =>
          fetch(url).then(
            () => 'online',
            () => 'offline'
          ),
        release.runtimeManifestUrl
      ),
      'the runtime was loaded from the network URL rather than the installed package'
    ).toBe('offline');
    await page.reload({ waitUntil: 'commit' });
    await controlled(page);
    await page.evaluate(() => {
      location.hash = '#practice';
    });
    const start = page.getByRole('button', { name: 'Start' });
    await expect(start).toBeEnabled();
    await start.click();
    await expect(page.getByRole('button', { name: 'Stop', exact: true })).toBeVisible();
    // A take shorter than one second of audio is not kept.
    await takeLogged(page);
    await page.getByRole('button', { name: 'Stop' }).click();
    // Stopping keeps the take in the browser store and opens its recap.
    await expect(page.getByRole('region', { name: 'Take recap' })).toBeVisible();
    // The take's line is in the card on a phone and in the transport from 640 px; one of them shows.
    await expect(page.getByText(/ take, 0:0[2-9]$/).locator('visible=true')).toBeVisible();
  } finally {
    await server.close();
  }
});
