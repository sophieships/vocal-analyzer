// Routing through the real service worker (web/app/packages/service-worker.ts) in the assembled
// release, served with Cloudflare Pages semantics by web/deploy/preview.mjs.
import { expect, test } from './fixtures.mjs';
import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { startPreview } from '../../web/deploy/preview.mjs';
import { LICENSE, NOTICES } from './release-fixture.mjs';

test.use({ baseURL: process.env.E2E_ORIGIN });

const releaseFile = (path) => resolve(process.env.E2E_RELEASE_DIR, path);
const release = async () => JSON.parse(await readFile(releaseFile('release.json'), 'utf8'));

// Opens the application and waits until its service worker controls the page, which means the
// worker has installed the verified shell and activated.
async function openInstalledApplication(page, url = '/') {
  await page.goto(url);
  await page.waitForFunction(() => navigator.serviceWorker.controller !== null);
}

const controlled = (page) => page.evaluate(() => navigator.serviceWorker.controller !== null);

test('source, notice and license pages bypass the installed application shell', async ({
  page,
}) => {
  await openInstalledApplication(page);
  const { noticesUrl } = await release();
  const pages = [
    ['/sources.html', /Source and licenses/],
    ['/sources', /Source and licenses/],
    [noticesUrl, NOTICES],
    [noticesUrl.replace('NOTICES.md', 'LICENSES/fixture/COPYING'), LICENSE],
  ];
  for (const [path, text] of pages) {
    const response = await page.goto(path);
    expect(response.status(), path).toBe(200);
    expect(await controlled(page), path).toBe(true);
    await expect(page.locator('body'), path).toContainText(text);
  }
  const pinned = await page.goto('/release.json');
  expect(await pinned.json()).toEqual(await release());
});

test('unknown paths return the 404 page, never the application', async ({ page }) => {
  await openInstalledApplication(page);
  for (const path of ['/studio', '/api/v1/sessions', '/runtime/unknown/NOTICES.md']) {
    const response = await page.goto(path);
    expect(response.status(), path).toBe(404);
    await expect(page, path).toHaveTitle('Page not found');
  }
});

test('offline, the installed shell opens the application and its help, but not other pages', async ({
  page,
}) => {
  // A server of its own, stopped to take the site offline. Its port gives it a separate origin,
  // so the worker it installs is independent of the other tests.
  const preview = await startPreview({ dir: process.env.E2E_RELEASE_DIR });
  try {
    await openInstalledApplication(page, preview.url);
    const title = await page.title();
    await preview.close();
    await page.goto(preview.url);
    await expect(page).toHaveTitle(title);
    const docs = JSON.parse(await readFile(releaseFile('docs/manifest.json'), 'utf8'));
    await page.goto(`${preview.url}/docs/pitch`);
    await expect.poll(() => page.title()).toContain(docs.pitch);
    await expect(page.goto(`${preview.url}/sources`)).rejects.toThrow();
  } finally {
    await preview.close();
  }
});

test('the sources page gives this site as the download origin', async ({ page, baseURL }) => {
  await page.goto('/sources');
  await expect(page.locator('#origin')).toHaveText(new URL(baseURL).origin);
});

test('only the Pyodide worker may evaluate generated code', async ({ page }) => {
  await openInstalledApplication(page);
  const probe = '/assets/pyodide-worker/pyodide-policy-probe.js';
  // runtime.ts imports the Pyodide loader from a blob: URL; the loader evaluates generated
  // JavaScript and compiles WebAssembly.
  expect(
    await page.evaluate(
      (url) =>
        new Promise((resolve, reject) => {
          const worker = new Worker(url, { type: 'module' });
          worker.onmessage = (event) => resolve(event.data);
          worker.onerror = (event) => reject(new Error(event.message));
        }),
      probe
    )
  ).toEqual({ eval: true, blobModule: 'evaluates', webAssembly: true });
  // The same module run by the page gets the page's policy.
  expect(
    await page.evaluate(
      (url) =>
        new Promise((resolve, reject) => {
          const script = document.createElement('script');
          script.type = 'module';
          script.src = url;
          script.onload = () => resolve(globalThis.pyodidePolicyProbe);
          script.onerror = () => reject(new Error('probe did not load'));
          document.head.append(script);
        }),
      probe
    )
  ).toEqual({ eval: false, blobModule: expect.stringMatching(/^refused/), webAssembly: true });
});

test('the speaker worker cannot evaluate generated code', async ({ page }) => {
  await openInstalledApplication(page);
  expect(
    await page.evaluate(
      (url) =>
        new Promise((resolve, reject) => {
          const probe = new Worker(url, { type: 'module' });
          probe.onmessage = (event) => resolve(event.data);
          probe.onerror = (event) => reject(new Error(event.message));
        }),
      '/assets/speaker-worker/pyodide-policy-probe.js'
    )
  ).toEqual({ eval: false, blobModule: expect.stringMatching(/^refused/), webAssembly: true });
});

test('the speaker worker runs ONNX Runtime from the published speaker package', async ({
  page,
}) => {
  await openInstalledApplication(page);
  const { speakerPackage } = await release();
  const delivery = JSON.parse(await readFile(releaseFile('delivery.json'), 'utf8'));
  const worker =
    '/' +
    delivery.files.find((file) =>
      /^assets\/speaker-worker\/speaker\.worker-[^/]+\.js$/.test(file.path)
    ).path;
  // The worker imports the package's ONNX Runtime module from a blob: URL and compiles its WebAssembly.
  const result = await page.evaluate(
    async ({ worker, base }) => {
      const read = async (name) =>
        new Uint8Array(await (await fetch(`${base}/${name}`)).arrayBuffer());
      const [model, wasm, module] = await Promise.all(
        [
          'voxceleb_resnet34_LM.onnx',
          'ort-wasm-simd-threaded.wasm',
          'ort-wasm-simd-threaded.mjs',
        ].map(read)
      );
      const frames = 20;
      return new Promise((resolve, reject) => {
        const speaker = new Worker(worker, { type: 'module' });
        speaker.onmessage = ({ data }) =>
          resolve({
            type: data.type,
            message: data.message,
            values: data.embedding?.embedding.length,
          });
        speaker.onerror = (event) => reject(new Error(event.message));
        speaker.postMessage({
          model,
          wasm,
          module,
          frames,
          features: new Float32Array(frames * 80).fill(0.5),
        });
      });
    },
    { worker, base: speakerPackage.manifestUrl.replace(/\/manifest\.json$/, '') }
  );
  expect(result).toEqual({ type: 'complete', values: 256 });
});

test('the first visit installs the application shell without the speaker-similarity runtime', async ({
  page,
}) => {
  await openInstalledApplication(page);
  const cached = await page.evaluate(async () => {
    const paths = [];
    for (const name of (await caches.keys()).filter((name) => name.startsWith('vocal-shell-'))) {
      for (const request of await (await caches.open(name)).keys())
        paths.push(new URL(request.url).pathname);
    }
    return paths;
  });
  expect(cached).toContain('/index.html');
  // The speaker worker receives the ONNX Runtime WebAssembly from the installed speaker package.
  expect(cached.filter((path) => path.includes('ort-wasm'))).toEqual([]);
});

test('Chart.js loads only when the benchmark route opens', async ({ page }) => {
  const chartChunk = /\/assets\/chart-[^/]+\.js$/;
  const chartRequests = [];
  page.on('request', (request) => {
    if (chartChunk.test(new URL(request.url()).pathname)) chartRequests.push(request.url());
  });
  await openInstalledApplication(page);
  for (const [route, view] of [
    ['practice', '#practice-view'],
    ['recordings', '#analyzer-view'],
    ['progress', '#progress-view'],
    ['settings', '#settings-view'],
  ]) {
    await page.evaluate((route) => {
      location.hash = route;
    }, route);
    await expect(page.locator(view)).toBeVisible();
  }
  expect(chartRequests).toEqual([]);
  const loaded = page.waitForResponse((response) =>
    chartChunk.test(new URL(response.url()).pathname)
  );
  await page.evaluate(() => {
    location.hash = 'benchmarks';
  });
  expect((await loaded).ok()).toBe(true);
  expect(chartRequests).toHaveLength(1);
});

test('a fresh worker times edits and extracts speaker features offline without the analyzer', async ({
  page,
  context,
}) => {
  await openInstalledApplication(page);
  const delivery = JSON.parse(await readFile(releaseFile('delivery.json'), 'utf8'));
  const path = delivery.files.find((file) =>
    /^assets\/pyodide-worker\/acoustic\.worker-[^/]+\.js$/.test(file.path)
  ).path;
  const requests = [];
  context.on('request', (req) => {
    if (/\/(runtime-packages|runtime|pyodide)\//.test(req.url())) requests.push(req.url());
  });
  await context.setOffline(true);
  const result = await page.evaluate(async (path) => {
    const worker = new Worker('/' + path, { type: 'module' });
    const run = (input) =>
      new Promise((resolve, reject) => {
        worker.onmessage = ({ data }) => resolve(data);
        worker.onerror = (event) => reject(new Error(event.message));
        worker.postMessage(input);
      });
    try {
      const edit = await run({
        request: {
          version: 1,
          type: 'edit-transcript',
          requestId: 'edit',
          jobId: 'one',
          generation: 0,
          previous: null,
          result: null,
          words: [{ text: 'hello', start: 0, end: 1 }],
        },
      });
      const samples = new Float32Array(16000);
      const tensor = await run({
        kind: 'speaker-features',
        id: 'features',
        audio: { samples, sampleRate: 16000 },
        byteLength: samples.byteLength,
        name: 'take.wav',
      });
      return {
        words: edit.result?.words,
        frames: tensor.frames,
        features: tensor.features?.length,
      };
    } finally {
      worker.terminate();
    }
  }, path);
  expect(result).toEqual({
    words: [{ text: 'hello', start: 0, end: 1, changed: true }],
    frames: 98,
    features: 7840,
  });
  expect(requests).toEqual([]);
});
