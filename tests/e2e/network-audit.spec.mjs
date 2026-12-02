// Voice data stays in the browser. Every request made while a recording is
// uploaded, a Practice take is recorded, a backup is exported and the page is reloaded is recorded
// twice: by the browser (page, workers and, in Chromium, the service worker) and by the server
// that serves the release. Each must be a GET to the release's own origin without a body or a
// query other than the service worker's version, and the server must answer each with a file of
// the release or a redirect within it, so a refused cross-origin attempt, reported to the server,
// fails the audit too.
import { expect, test } from './fixtures.mjs';
import { readFile } from 'node:fs/promises';
import { fakeMicrophone } from './browsers.mjs';
import { assembleRelease, site, startPracticeTake, takeLogged } from './releases.mjs';
import { silentWav } from './seed.mjs';

test.use({ launchOptions: fakeMicrophone() });

// Assembling a release takes as long as the runner's load makes it, so it runs before the test's
// own time starts.
let assembled;
test.beforeAll(async ({ browserName }) => {
  if (browserName !== 'webkit') assembled = await assembleRelease({ pyodide: true });
});

test('upload, a Practice take, backup export and reload request only static files from the release origin', async ({
  page,
  context,
  browserName,
}) => {
  test.skip(
    browserName === 'webkit',
    'Playwright WebKit cannot open the application store and package cache together'
  );
  const served = [];
  // The release's Content-Security-Policy refuses a request to another origin before the browser
  // reports it. With a report URI added to every policy, the page, its workers and the service
  // worker post each refusal to the server, where the audit sees it as a POST.
  const server = await site(assembled, {
    onRequest: (request) => served.push(request),
    cspReportUri: '/csp-report',
  });
  const requested = [];
  context.on('request', (request) =>
    requested.push({
      url: request.url(),
      method: request.method(),
      body: request.postDataBuffer()?.length ?? 0,
    })
  );
  const sockets = [];
  page.on('websocket', (socket) => sockets.push(socket.url()));
  try {
    await page.goto(`${server.url}/#recordings`);
    await page.waitForFunction(() => navigator.serviceWorker.controller !== null);

    // Upload: the fixture runtime has no Pyodide, so the analysis fails and the recording is
    // kept as a "Couldn't finish" row.
    await page.locator('#file-input').setInputFiles({ ...silentWav(), name: 'audit-upload.wav' });
    const consent = page.getByRole('dialog', { name: 'Download the analyzer to this browser?' });
    await expect(consent).toBeVisible();
    const manifest = assembled.release.runtimeManifestUrl;
    const runtimeBase = manifest.replace(/manifest\.json$/, '');
    const beforeConsent = served
      .map(({ path }) => path)
      .filter((path) => path.startsWith(runtimeBase) || path.startsWith('/runtime-packages/'));
    expect([...new Set(beforeConsent)]).toEqual([manifest]);
    await consent.getByRole('button', { name: 'Download and continue' }).click();
    const library = page.getByRole('region', { name: 'Recordings' });
    await expect(library.getByText("Couldn't finish")).toBeVisible({ timeout: 60_000 });

    // Recording: a Practice take from the fake microphone, kept in the browser store on Stop.
    await startPracticeTake(page);
    await expect(page.getByRole('button', { name: 'Stop', exact: true })).toBeVisible();
    await takeLogged(page);
    await page.getByRole('button', { name: 'Stop', exact: true }).click();
    await expect(page.getByRole('region', { name: 'Take recap' })).toBeVisible();

    // Export: the backup holds the uploaded recording's audio.
    await page.evaluate(() => {
      location.hash = '#settings';
    });
    await expect(
      page.getByText(
        /^(Using .+|This browser does not report how much storage Vocal Analyzer uses\.)$/
      )
    ).toBeVisible();
    const downloaded = page.waitForEvent('download');
    await page.getByRole('button', { name: 'Export backup' }).press('Enter');
    const backup = test.info().outputPath('audit.vab');
    await (await downloaded).saveAs(backup);
    expect((await readFile(backup)).length).toBeGreaterThan(32_044);

    // Reload: the uploaded recording is still listed.
    await page.evaluate(() => {
      location.hash = '#recordings';
    });
    await page.reload();
    await expect(library.getByRole('button', { name: 'Try again audit-upload' })).toBeVisible();
  } finally {
    await server.close();
  }

  const origin = new URL(server.url).origin;
  // The one query the release sends: the page registers the service worker with its shell version.
  const allowedQuery = (path, query) =>
    query === '' ||
    (path === '/package-service-worker.js' && query === `?version=${assembled.shell.version}`);
  const offending = requested.filter(({ url, method, body }) => {
    const { protocol } = new URL(url);
    if (protocol === 'blob:' || protocol === 'data:') return false;
    const parsed = new URL(url);
    return (
      parsed.origin !== origin ||
      !allowedQuery(parsed.pathname, parsed.search) ||
      method !== 'GET' ||
      body > 0
    );
  });
  expect(offending).toEqual([]);
  expect(sockets).toEqual([]);
  // The audit saw the page load and the runtime download.
  expect(served.some(({ path }) => path === '/')).toBe(true);
  expect(served.some(({ path }) => path.endsWith('/manifest.json'))).toBe(true);
  // Pages redirects a page's .html address to the address without it, within the release.
  const notStatic = served.filter(
    ({ method, path, query, status, file, location }) =>
      method !== 'GET' ||
      !allowedQuery(path, query) ||
      !(
        (status === 200 && [path, `${path}index.html`, `${path}.html`].includes(file)) ||
        (status === 308 && location.startsWith('/') && !location.startsWith('//'))
      )
  );
  expect(notStatic).toEqual([]);
});
