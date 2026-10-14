// Voice data stays in the browser (#582 rows 7 and 11). Every request made while a recording is
// uploaded, a Practice take is recorded, a backup is exported and the page is reloaded is recorded
// twice: by the browser (page, workers and, in Chromium, the service worker) and by the server
// that serves the release. Each must be a GET to the release's own origin without a body or a
// query other than the service worker's version, and the server must answer each with a file of
// the release or a redirect within it. The page must report no Content-Security-Policy violation.
import { expect, test } from '@playwright/test';
import { readFile } from 'node:fs/promises';
import { fakeMicrophone } from './browsers.mjs';
import { agreeToRuntimeDownload, assembleRelease, loggedTakeSeconds, site, startPracticeTake } from './releases.mjs';
import { silentWav } from './seed.mjs';

test.use({ launchOptions: fakeMicrophone() });

test('upload, a Practice take, backup export and reload request only static files from the release origin', async ({ page, context, browserName }) => {
  test.skip(browserName === 'webkit', 'Playwright WebKit cannot open the application store and package cache together');
  const served = [];
  const assembled = await assembleRelease({ pyodide: true });
  const server = await site(assembled, { onRequest: request => served.push(request) });
  const requested = [];
  context.on('request', request => requested.push({
    url: request.url(), method: request.method(), body: request.postDataBuffer()?.length ?? 0,
  }));
  const sockets = [];
  page.on('websocket', socket => sockets.push(socket.url()));
  // The release's Content-Security-Policy refuses a request to another origin before the browser
  // reports it, so a refused attempt shows only as a violation event in the page or worker that
  // made it. Each global logs its violations; a worker's listener starts once Playwright reports
  // the worker; one that has ended by then rejects the evaluation and can make no more requests.
  // Playwright reaches the service worker only in Chromium.
  const violations = [];
  const report = () => self.addEventListener('securitypolicyviolation', event => {
    console.log(`csp-violation ${event.effectiveDirective} ${event.blockedURI}`);
  });
  const collect = message => { if (message.text().startsWith('csp-violation')) violations.push(message.text()); };
  await page.addInitScript(report);
  page.on('console', collect);
  page.on('worker', worker => worker.evaluate(report).catch(() => {}));
  context.on('serviceworker', worker => { worker.on('console', collect); worker.evaluate(report).catch(() => {}); });
  try {
    await page.goto(`${server.url}/#analyze`);
    await page.waitForFunction(() => navigator.serviceWorker.controller !== null);

    // Upload: the fixture runtime has no Pyodide, so the analysis fails and the recording is
    // kept under "Needs attention".
    await page.locator('#file-input').setInputFiles({ ...silentWav(), name: 'audit-upload.wav' });
    await agreeToRuntimeDownload(page, 'analyze', page.locator('#status-text').filter({ hasText: /recording|analy/i }));
    const library = page.getByRole('complementary', { name: 'Recording library' });
    await expect(library.getByText('Needs attention')).toBeVisible({ timeout: 60_000 });

    // Recording: a Practice take from the fake microphone, kept in the browser store on Stop.
    await startPracticeTake(page);
    await expect(page.getByText('Listening…')).toBeVisible();
    await expect.poll(() => loggedTakeSeconds(page)).toBeGreaterThanOrEqual(2);
    await page.getByRole('button', { name: 'Stop', exact: true }).click();
    await expect(page.getByText('Take recap')).toBeVisible();

    // Export: the backup holds the uploaded recording's audio.
    await page.evaluate(() => { location.hash = '#settings'; });
    await expect(page.getByText(/^(Using .+|This browser does not report how much storage Vocal Analyzer uses\.)$/)).toBeVisible();
    const downloaded = page.waitForEvent('download');
    await page.getByRole('button', { name: 'Export backup' }).press('Enter');
    const backup = test.info().outputPath('audit.vab');
    await (await downloaded).saveAs(backup);
    expect((await readFile(backup)).length).toBeGreaterThan(32_044);

    // Reload: the uploaded recording is still listed.
    await page.evaluate(() => { location.hash = '#analyze'; });
    await page.reload();
    await expect(library.getByRole('button', { name: 'Retry audit-upload.wav' })).toBeVisible();
  } finally {
    await server.close();
  }

  const origin = new URL(server.url).origin;
  // The one query the release sends: the page registers the service worker with its shell version.
  const allowedQuery = (path, query) => query === ''
    || path === '/package-service-worker.js' && query === `?version=${assembled.shell.version}`;
  const offending = requested.filter(({ url, method, body }) => {
    const { protocol } = new URL(url);
    if (protocol === 'blob:' || protocol === 'data:') return false;
    const parsed = new URL(url);
    return parsed.origin !== origin || !allowedQuery(parsed.pathname, parsed.search) || method !== 'GET' || body > 0;
  });
  expect(offending).toEqual([]);
  expect(sockets).toEqual([]);
  expect(violations).toEqual([]);
  // The audit saw the page load and the runtime download.
  expect(served.some(({ path }) => path === '/')).toBe(true);
  expect(served.some(({ path }) => path.endsWith('/manifest.json'))).toBe(true);
  // Pages redirects a page's .html address to the address without it, within the release.
  const notStatic = served.filter(({ method, path, query, status, file, location }) => method !== 'GET' || !allowedQuery(path, query)
    || !(status === 200 && [path, `${path}index.html`, `${path}.html`].includes(file)
      || status === 308 && location.startsWith('/') && !location.startsWith('//')));
  expect(notStatic).toEqual([]);
});
