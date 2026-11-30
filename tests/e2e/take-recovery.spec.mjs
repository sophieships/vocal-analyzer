// A live take whose tab is killed mid-capture is offered on the next load. Live capture runs the
// application's WebAssembly analyzer; Chromium supplies a fake microphone.
import { expect, test } from './fixtures.mjs';
import { fakeMicrophone } from './browsers.mjs';
import {
  assembleRelease,
  chooseFeminineReference,
  site,
  agreeToRuntimeDownload,
  takeLogged,
} from './releases.mjs';

test.use({ launchOptions: fakeMicrophone() });

test('a take whose tab crashed mid-capture is offered on the next load until it is discarded', async ({
  context,
  page,
  browserName,
}) => {
  // Crashing a renderer (no pagehide, no visibility change, no unload) needs the DevTools protocol.
  test.skip(
    browserName !== 'chromium',
    'The renderer crash is sent through the Chromium DevTools protocol'
  );
  const server = await site(await assembleRelease({ pyodide: true }));
  try {
    await page.goto(`${server.url}#practice`);
    await chooseFeminineReference(page);
    const start = page.getByRole('button', { name: 'Start', exact: true });
    await expect(start).toBeEnabled();
    await start.click();
    await agreeToRuntimeDownload(page, page.getByRole('button', { name: 'Stop', exact: true }));
    await expect(page.getByRole('button', { name: 'Stop', exact: true })).toBeVisible();
    // The crash loses audio the log has not written yet.
    await takeLogged(page);
    const devtools = await context.newCDPSession(page);
    const crashed = page.waitForEvent('crash');
    // The crashed renderer never answers the command, so only the crash event is awaited.
    void devtools.send('Page.crash').catch(() => undefined);
    await crashed;

    const reopened = await context.newPage();
    await reopened.goto(`${server.url}#practice`);
    const offer = reopened.getByRole('region', { name: 'Unsaved recordings' });
    await expect(offer).toContainText(/A live take .*, 0:0[2-9] long, was recorded but not saved/);
    await expect(offer.getByRole('button', { name: 'Save and analyze' })).toBeVisible();
    const [download] = await Promise.all([
      reopened.waitForEvent('download'),
      offer.getByRole('button', { name: 'Download' }).click(),
    ]);
    expect(download.suggestedFilename()).toBe('unsaved-take.wav');
    // A downloaded take is removed without a confirmation, when the undo bar closes 8 s later.
    await offer.getByRole('button', { name: 'Remove from this browser' }).click();
    await expect(offer).toBeHidden();
    await expect(reopened.locator('.va-undo')).toContainText('Removed the take from this browser');
    const logged = () =>
      reopened.evaluate(
        () =>
          new Promise((resolve, reject) => {
            const opening = indexedDB.open('vocal-analyzer-takes');
            opening.onerror = () => reject(opening.error);
            opening.onsuccess = () => {
              const count = opening.result.transaction('chunks').objectStore('chunks').count();
              count.onsuccess = () => {
                opening.result.close();
                resolve(count.result);
              };
              count.onerror = () => reject(count.error);
            };
          })
      );
    await expect.poll(logged, { timeout: 20000 }).toBe(0);
  } finally {
    await server.close();
  }
});
