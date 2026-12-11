import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { inventory, shellVersion } from '../../web/deploy/release.mjs';
import { fakeMicrophone, toneMicrophone } from './browsers.mjs';
import { expect, test } from './fixtures.mjs';
import { startInstalledApp } from './installed-app.mjs';
import { controlled, site, startPracticeTake, takeLogged } from './releases.mjs';

test.use({ launchOptions: fakeMicrophone() });

let app;
test.beforeAll(async () => {
  test.setTimeout(120_000);
  app = await startInstalledApp();
});
test.afterAll(async () => {
  await app?.close();
});

function policyViolations(page) {
  const violations = [];
  page.on('console', (message) => {
    if (/content[- ]security[- ]policy|permissions[- ]policy/i.test(message.text()))
      violations.push(message.text());
  });
  return violations;
}

test('the app shell and Swagger UI send their own security policies', async ({ request }) => {
  const [shell, docs] = await Promise.all([
    request.get(`${app.origin}/`),
    request.get(`${app.origin}/api/docs`),
  ]);
  for (const response of [shell, docs]) {
    expect(response.status()).toBe(200);
    expect(response.headers()['referrer-policy']).toBe('no-referrer');
    expect(response.headers()['permissions-policy']).toBe(
      'microphone=(self), camera=(), geolocation=()'
    );
    expect(response.headers()['content-security-policy']).toContain("frame-ancestors 'none'");
  }
  expect(shell.headers()['content-security-policy']).toMatch(
    /\bscript-src 'self' 'wasm-unsafe-eval';/
  );
  expect(docs.headers()['content-security-policy']).toMatch(
    /\bscript-src [^;]*https:\/\/cdn\.jsdelivr\.net/
  );
});

test('an installed app upgraded with a warm shell cache reloads with the server policies', async ({
  page,
  request,
  browserName,
}, info) => {
  test.skip(browserName !== 'chromium', 'One browser covers the cache-first worker migration');
  const dir = info.outputPath('shell-upgrade');
  const script = 'package-service-worker.js';
  await mkdir(dir, { recursive: true });
  await writeFile(resolve(dir, 'index.html'), '<!doctype html><title>Installed app</title>');
  const files = (await inventory(dir)).map((file) => ({ ...file, path: `/${file.path}` }));
  const version = shellVersion(files);
  await writeFile(resolve(dir, 'shell-manifest.json'), JSON.stringify({ version, files }));
  await writeFile(resolve(dir, 'revoked-releases.json'), '{"shellVersions":[]}');
  // The browser release still ships the cache-first worker that the installed app used to share.
  await writeFile(resolve(dir, script), await readFile(resolve(process.env.E2E_APP_DIR, script)));
  await writeFile(resolve(dir, '_headers'), '');
  const server = await site({ dir });
  try {
    await page.goto(server.url);
    await page.evaluate(
      (url) => navigator.serviceWorker.register(url, { type: 'module' }),
      `/${script}?version=${version}`
    );
    await controlled(page);
    const cached = await page.reload();
    expect(cached.fromServiceWorker()).toBe(true);
    expect(await cached.headerValue('content-security-policy')).toBeNull();

    const shell = await request.get(app.origin);
    const worker = await request.get(`${app.origin}/${script}`);
    expect(worker.ok()).toBe(true);
    await writeFile(resolve(dir, script), await worker.body());
    const headers = ['content-security-policy', 'referrer-policy', 'permissions-policy'];
    await writeFile(
      resolve(dir, '_headers'),
      '/*\n' + headers.map((name) => `  ${name}: ${shell.headers()[name]}\n`).join('')
    );
    await server.deploy({ dir });
    await page.evaluate(async () => {
      const registration = await navigator.serviceWorker.ready;
      await registration.update();
      const update = registration.installing ?? registration.waiting;
      if (update)
        await new Promise((resolve) => {
          const changed = () => {
            if (update.state !== 'activated' && update.state !== 'redundant') return;
            update.removeEventListener('statechange', changed);
            resolve();
          };
          update.addEventListener('statechange', changed);
          changed();
        });
    });

    const reloaded = await page.reload();
    expect(reloaded.fromServiceWorker()).toBe(false);
    expect(await reloaded.headerValue('content-security-policy')).toContain(
      "frame-ancestors 'none'"
    );
    expect(await reloaded.headerValue('referrer-policy')).toBe('no-referrer');
    expect(await reloaded.headerValue('permissions-policy')).toBe(
      'microphone=(self), camera=(), geolocation=()'
    );
  } finally {
    await server.close();
  }
});

test('ReDoc searches the API and loads its logo from the installed app', async ({
  page,
  browserName,
}) => {
  test.skip(browserName !== 'chromium', 'One browser covers the ReDoc search and logo');
  const violations = policyViolations(page);
  await page.goto(`${app.origin}/api/redoc`);
  await page.getByTestId('search-trigger').click();
  const search = page.getByTestId('search-dialog');
  await search.getByPlaceholder('Search docs...').fill('health');
  await expect.soft(search.getByText('Health', { exact: true })).toBeVisible();
  const logo = page.getByRole('img', { name: 'redocly logo' });
  await expect.soft(logo).toHaveJSProperty('complete', true);
  expect(violations).toEqual([]);
  expect(await logo.evaluate((image) => new URL(image.currentSrc).origin)).toBe(app.origin);
  expect(await logo.evaluate((image) => image.naturalWidth)).toBeGreaterThan(0);
});

test('recording, analyzing and loading the saved audio log no policy violations', async ({
  page,
  browserName,
}) => {
  test.skip(browserName === 'webkit', 'The fake microphone supports Chromium and Firefox');
  test.setTimeout(120_000);
  const violations = policyViolations(page);
  await page.addInitScript(toneMicrophone);
  await page.goto(app.origin);

  await startPracticeTake(page);
  await takeLogged(page);
  await page.getByRole('button', { name: 'Stop', exact: true }).click();
  await page.getByRole('button', { name: 'Save and analyze', exact: true }).click();

  await expect(page.getByText('The full reading is ready', { exact: true })).toBeVisible({
    timeout: 60_000,
  });
  await expect(
    page.locator('.va-saved-card').getByRole('button', { name: 'Play', exact: true })
  ).toBeEnabled();
  expect(violations).toEqual([]);
});
