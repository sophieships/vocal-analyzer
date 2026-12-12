import { test } from './fixtures.mjs';
import { fakeMicrophone } from './browsers.mjs';
import {
  controlled,
  expect,
  loggedTakeSeconds,
  openInstalledApplication,
  startPracticeTake,
  stopAndSaveTake,
} from './releases.mjs';

test.use({ launchOptions: fakeMicrophone() });

test('Practice captures and saves the first take offline after the shell loads', async ({
  page,
  context,
  browserName,
}) => {
  test.skip(browserName === 'webkit', 'No fake microphone in WebKit');
  await openInstalledApplication(page, process.env.E2E_ORIGIN);
  await context.setOffline(true);
  await page.reload({ waitUntil: 'commit' });
  await controlled(page);
  await startPracticeTake(page);
  await stopAndSaveTake(page);
  await expect.poll(() => loggedTakeSeconds(page)).toBe(0);
});
