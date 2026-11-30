// With the network off, once the runtime is installed, the page reloads and analyzes a new file.
// The test serves the release under test on its own port, a separate origin, so that it can close
// the server.
import { expect, test } from '../fixtures.mjs';
import { openInstalledApplication, readRelease, site } from '../releases.mjs';
import { SPEECH_MP3, SPEECH_WAV, analyze, expectSpeechMedian, libraryRows } from './studio.mjs';

test('after the runtime is installed, the page reloads and analyzes an uploaded file with the network off', async ({
  page,
}) => {
  const { release, dir } = await readRelease(process.env.E2E_RELEASE_DIR);
  const server = await site({ dir });
  try {
    await openInstalledApplication(page, server.url);
    expectSpeechMedian(await analyze(page, SPEECH_WAV));
    await server.close();
    // Neither the closed server nor the HTTP cache answers for the runtime on the network.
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
    await page.reload();
    await page.waitForFunction(() => navigator.serviceWorker.controller !== null);
    expectSpeechMedian(await analyze(page, SPEECH_MP3));
    await expect(libraryRows(page)).toHaveCount(2);
  } finally {
    await server.close();
  }
});
