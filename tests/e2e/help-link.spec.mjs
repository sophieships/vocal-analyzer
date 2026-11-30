// Settings opens the user guide from the Help row (phone) or the index (desktop), and the privacy
// page from the Privacy row. The release carries the browser help pages that global-setup builds
// as the Pages release does, so the guide that opens is the real one with its docs layout.
// Settings shows its sections only once it has read the saved settings, which needs the origin
// private file system.
import { expect, test } from './fixtures.mjs';
import { assembleRelease, site } from './releases.mjs';
import { skipWithoutFileSystem } from './seed.mjs';

let server;
test.beforeAll(async () => {
  server = await site(await assembleRelease());
});
test.afterAll(async () => {
  await server?.close();
});

for (const [form, viewport] of [
  ['desktop', { width: 1280, height: 800 }],
  ['phone', { width: 375, height: 667 }],
]) {
  test(`at ${form} width Settings opens the user guide`, async ({ page }) => {
    await skipWithoutFileSystem(page, server.url);
    await page.setViewportSize(viewport);
    await page.goto(`${server.url}#practice`);
    await expect(page.locator('#practice-view')).toBeVisible();
    // Desktop reaches Settings from the sidebar; phones from the tab bar.
    const settings =
      form === 'desktop'
        ? page
            .locator('body > aside.va-sidebar')
            .getByRole('link', { name: 'Settings', exact: true })
        : page.locator('body > nav.va-tabbar').getByRole('link', { name: 'Settings', exact: true });
    await settings.click();
    await expect(page.locator('#settings-view')).toBeVisible();
    const help = page.locator('#settings-view').getByRole('link', { name: /^Help/ });
    await help.scrollIntoViewIfNeeded();
    await expect(help).toBeInViewport({ ratio: 1 });
    const [guide] = await Promise.all([page.waitForEvent('popup'), help.click()]);
    await guide.waitForLoadState();
    expect(new URL(guide.url()).pathname).toBe('/docs/');
    // The docs layout: the page list beside the page's content.
    await expect(guide.getByRole('complementary')).toBeVisible();
    await expect(guide.getByRole('main').getByRole('heading', { level: 1 })).toBeVisible();
    // The guide wears the app's theme and typeface: the page color of the app's current theme and
    // the face of the Help link that opened it.
    const background = (target) =>
      target.evaluate(() => getComputedStyle(document.body).backgroundColor);
    const face = (locator) => locator.evaluate((element) => getComputedStyle(element).fontFamily);
    expect(await background(guide)).toBe(await background(page));
    expect(await face(guide.getByRole('main'))).toBe(await face(help));
    await guide.close();
  });
}

// The browser release carries the privacy page, which the Privacy row opens.
test('Settings opens the privacy page', async ({ page }) => {
  await skipWithoutFileSystem(page, server.url);
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto(`${server.url}#settings`);
  const privacy = page.locator('#settings-view').getByRole('link', { name: /^Privacy/ });
  await privacy.scrollIntoViewIfNeeded();
  const [guide] = await Promise.all([page.waitForEvent('popup'), privacy.click()]);
  await guide.waitForLoadState();
  expect(new URL(guide.url()).pathname).toBe('/docs/privacy');
  await expect(
    guide.getByRole('main').getByRole('heading', { level: 1, name: 'Where your voice goes' })
  ).toBeVisible();
  await guide.close();
});
