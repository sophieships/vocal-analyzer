// The rail's Help link on every surface, at desktop and phone width, opens the user guide. The
// release carries the browser help pages that global-setup builds as the Pages release does, so
// the guide that opens is the real one with its docs layout.
import { expect, test } from '@playwright/test';
import { assembleRelease, site } from './releases.mjs';

let server;
test.beforeAll(async () => { server = await site(await assembleRelease()); });
test.afterAll(async () => { await server?.close(); });

for (const [form, viewport] of [['desktop', { width: 1280, height: 800 }], ['phone', { width: 375, height: 667 }]]) {
  test(`at ${form} width the rail's Help link on every surface opens the user guide`, async ({ page }) => {
    await page.setViewportSize(viewport);
    for (const [hash, view] of [['#home', '#home-view'], ['#analyze', '#analyzer-view'], ['#practice', '#practice-view'], ['#settings', '#settings-view']]) {
      await page.goto(`${server.url}${hash}`);
      await expect(page.locator(view)).toBeVisible();
      const help = page.locator('header.va-rail').getByRole('link', { name: 'Help', exact: true });
      await expect(help, hash).toBeInViewport({ ratio: 1 });
      const [guide] = await Promise.all([page.waitForEvent('popup'), help.click()]);
      await guide.waitForLoadState();
      expect(new URL(guide.url()).pathname, hash).toBe('/docs/');
      // The docs layout: the page list beside the page's content.
      await expect(guide.getByRole('complementary'), hash).toBeVisible();
      await expect(guide.getByRole('main').getByRole('heading', { level: 1 }), hash).toBeVisible();
      await guide.close();
    }
  });
}
