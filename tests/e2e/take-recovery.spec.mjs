// A live take whose tab is killed mid-capture is offered on the next load. The release's
// fixture runtime has a stand-in Pyodide loader that is enough to start live capture
// (release-fixture.mjs); Chromium supplies a fake microphone.
import { expect, test } from '@playwright/test';
import { mkdtemp } from 'node:fs/promises';
import { resolve } from 'node:path';
import { startPreview } from '../../web/deploy/preview.mjs';
import { assemble, writeRuntimeFixture } from './release-fixture.mjs';

test.use({
  launchOptions: [async ({ browserName }, use) => {
    await use(browserName === 'chromium' ? { args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'] } : {});
  }, { scope: 'worker' }],
});

test('a take whose tab crashed mid-capture is offered on the next load until it is discarded', async ({ context, page, browserName }) => {
  // Crashing a renderer (no pagehide, no visibility change, no unload) needs the DevTools protocol.
  test.skip(browserName !== 'chromium', 'The renderer crash is sent through the Chromium DevTools protocol');
  const directory = await mkdtemp(resolve(process.env.E2E_WORK_DIR, 'release-'));
  const paths = { app: process.env.E2E_APP_DIR, docs: process.env.E2E_DOCS_DIR, runtime: resolve(directory, 'runtime'), output: resolve(directory, 'release') };
  await writeRuntimeFixture(paths.runtime, { pyodide: true });
  const assembled = assemble(paths);
  if (assembled.status !== 0) throw new Error(`Release assembly failed:\n${assembled.stderr}`);
  const preview = await startPreview({ dir: paths.output });
  try {
    await page.goto(`${preview.url}#practice`);
    const start = page.getByRole('button', { name: 'Start' });
    await expect(start).toBeEnabled();
    await start.click();
    await expect(page.getByText('Listening…')).toBeVisible();
    await page.waitForTimeout(2500);
    const devtools = await context.newCDPSession(page);
    const crashed = page.waitForEvent('crash');
    // The crashed renderer never answers the command, so only the crash event is awaited.
    void devtools.send('Page.crash').catch(() => undefined);
    await crashed;

    const reopened = await context.newPage();
    await reopened.goto(`${preview.url}#home`);
    const offer = reopened.getByRole('region', { name: 'Unsaved recordings' });
    await expect(offer).toContainText(/A live take .*, 0:0[2-9] long, was recorded but not saved/);
    await expect(offer.getByRole('button', { name: 'Save and analyze' })).toBeVisible();
    const [download] = await Promise.all([reopened.waitForEvent('download'), offer.getByRole('button', { name: 'Download' }).click()]);
    expect(download.suggestedFilename()).toBe('unsaved-take.wav');
    // A downloaded take is removed without a confirmation.
    await offer.getByRole('button', { name: 'Remove from this browser' }).click();
    await expect(offer).toBeHidden();
    const logged = await reopened.evaluate(() => new Promise((resolve, reject) => {
      const opening = indexedDB.open('vocal-analyzer-takes');
      opening.onerror = () => reject(opening.error);
      opening.onsuccess = () => {
        const count = opening.result.transaction('chunks').objectStore('chunks').count();
        count.onsuccess = () => { opening.result.close(); resolve(count.result); };
        count.onerror = () => reject(count.error);
      };
    }));
    expect(logged).toBe(0);
  } finally {
    await preview.close();
  }
});
