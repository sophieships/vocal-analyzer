// Settings → More settings opens the user guide, at desktop and phone width. The release carries
// the browser help pages that global-setup builds as the Pages release does, so the guide that
// opens is the real one with its docs layout. Settings shows its sections only once it has read
// the saved settings, which needs the origin private file system.
import { expect, test } from '@playwright/test';
import { assembleRelease, site } from './releases.mjs';
import { skipWithoutFileSystem } from './seed.mjs';

let server;
test.beforeAll(async () => { server = await site(await assembleRelease()); });
test.afterAll(async () => { await server?.close(); });

for (const [form, viewport] of [['desktop', { width: 1280, height: 800 }], ['phone', { width: 375, height: 667 }]]) {
  test(`at ${form} width Settings opens the user guide`, async ({ page }) => {
    await skipWithoutFileSystem(page, server.url);
    await page.setViewportSize(viewport);
    await page.goto(`${server.url}#home`);
    await expect(page.locator('#home-view')).toBeVisible();
    // Desktop reaches Settings from the header's gear; phones from the tab bar.
    const settings = form === 'desktop'
      ? page.locator('body > header.va-header').getByRole('link', { name: 'Settings', exact: true })
      : page.locator('body > nav.va-tabbar').getByRole('link', { name: 'Settings', exact: true });
    await settings.click();
    await expect(page.locator('#settings-view')).toBeVisible();
    const help = page.locator('#settings-view').getByRole('link', { name: 'Open the user guide', exact: true });
    await help.scrollIntoViewIfNeeded();
    await expect(help).toBeInViewport({ ratio: 1 });
    const [guide] = await Promise.all([page.waitForEvent('popup'), help.click()]);
    await guide.waitForLoadState();
    expect(new URL(guide.url()).pathname).toBe('/docs/');
    // The docs layout: the page list beside the page's content.
    await expect(guide.getByRole('complementary')).toBeVisible();
    await expect(guide.getByRole('main').getByRole('heading', { level: 1 })).toBeVisible();
    await guide.close();
  });
}
