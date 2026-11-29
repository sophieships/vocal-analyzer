import { fakeMicrophone, toneMicrophone } from './browsers.mjs';
import { expect, test } from './fixtures.mjs';
import { startInstalledApp } from './installed-app.mjs';
import { startPracticeTake, takeLogged } from './releases.mjs';

test.use({ launchOptions: fakeMicrophone() });

let app;
test.beforeAll(async () => {
  test.setTimeout(120_000);
  app = await startInstalledApp();
});
test.afterAll(async () => { await app?.close(); });

test('the app shell and Swagger UI send their own security policies', async ({ request }) => {
  const [shell, docs] = await Promise.all([
    request.get(`${app.origin}/`),
    request.get(`${app.origin}/api/docs`),
  ]);
  for (const response of [shell, docs]) {
    expect(response.status()).toBe(200);
    expect(response.headers()['referrer-policy']).toBe('no-referrer');
    expect(response.headers()['permissions-policy']).toBe('microphone=(self), camera=(), geolocation=()');
    expect(response.headers()['content-security-policy']).toContain("frame-ancestors 'none'");
  }
  expect(shell.headers()['content-security-policy']).toMatch(/\bscript-src 'self';/);
  expect(docs.headers()['content-security-policy']).toMatch(/\bscript-src [^;]*https:\/\/cdn\.jsdelivr\.net/);
});

test('recording, analyzing and loading the saved audio log no policy violations', async ({ page, browserName }) => {
  test.skip(browserName === 'webkit', 'The fake microphone supports Chromium and Firefox');
  test.setTimeout(120_000);
  const violations = [];
  page.on('console', message => {
    if (/content[- ]security[- ]policy|permissions[- ]policy/i.test(message.text())) violations.push(message.text());
  });
  await page.addInitScript(toneMicrophone);
  await page.goto(app.origin);

  await startPracticeTake(page);
  await takeLogged(page);
  await page.getByRole('button', { name: 'Stop', exact: true }).click();
  await page.getByRole('button', { name: 'Save and analyze', exact: true }).click();

  await expect(page.getByText('The full reading is ready', { exact: true })).toBeVisible({ timeout: 60_000 });
  await expect(page.locator('.va-saved-card').getByRole('button', { name: 'Play', exact: true })).toBeEnabled();
  expect(violations).toEqual([]);
});
