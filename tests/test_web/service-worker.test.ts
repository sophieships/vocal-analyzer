import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { runInNewContext } from 'node:vm';
import test from 'node:test';
import { buildSync } from 'esbuild';
import { memoryCacheStorage } from './browser-cache-fixture';

const code = buildSync({
  entryPoints: ['web/app/packages/service-worker.ts'],
  bundle: true,
  write: false,
  format: 'iife',
  define: { 'import.meta.env': JSON.stringify({ VITE_APPLICATION_MODE: 'browser' }) },
}).outputFiles[0]!.text;
const origin = 'https://app.test';
const descriptor = (path: string, value: string) => ({
  path,
  size_bytes: Buffer.byteLength(value),
  sha256: createHash('sha256').update(value).digest('hex'),
});

function worker(version: string, caches: CacheStorage, fetcher: typeof fetch) {
  const listeners: Record<string, (event: unknown) => void> = {};
  runInNewContext(code, {
    URL,
    Response,
    Request,
    Headers,
    Uint8Array,
    TextEncoder,
    TextDecoder,
    crypto,
    location: new URL(`/package-service-worker.js?version=${version}`, origin),
    fetch: fetcher,
    caches,
    clients: { claim: async () => {} },
    addEventListener: (name: string, callback: (event: unknown) => void) => {
      listeners[name] = callback;
    },
  });
  return {
    install: () => {
      let done!: Promise<void>;
      listeners.install!({
        waitUntil: (promise: Promise<void>) => {
          done = promise;
        },
      });
      return done;
    },
    fetch: (path: string, mode = 'cors', method = 'GET') => {
      let response: Promise<Response> | undefined;
      // The browser ignores the outcome of a lifetime promise, such as the revoked-release check.
      listeners.fetch!({
        request: { url: new URL(path, origin).href, method, mode },
        respondWith: (promise: Promise<Response>) => {
          response = promise;
        },
        waitUntil: (promise: Promise<unknown>) => {
          promise.catch(() => {});
        },
      });
      return response;
    },
  };
}

test('offline shell preserves isolation headers and pins release during a newer deployment', async () => {
  const caches = memoryCacheStorage();
  const version = '1'.repeat(64);
  const html = '<!doctype html><title>Installed application</title>';
  const release = JSON.stringify({ runtimeId: 'runtime-v1' });
  const help = '<!doctype html><title>Pitch documentation</title>';
  const inventory = {
    version,
    files: [
      descriptor('/index.html', html),
      descriptor('/release.json', release),
      descriptor('/docs/pitch.html', help),
    ],
  };
  const responses = new Map([
    ['/docs/pitch.html', help],
    ['/index.html', html],
    ['/release.json', release],
    ['/shell-manifest.json', JSON.stringify(inventory)],
  ]);
  let offline = false;
  const fetcher: typeof fetch = async (input) => {
    if (offline) throw new Error('Airplane mode');
    const path = new URL(input instanceof URL || typeof input === 'string' ? input : input.url)
      .pathname;
    return new Response(responses.get(path), {
      headers: {
        'Content-Type': path.endsWith('.html') ? 'text/html' : 'application/json',
        'Cross-Origin-Opener-Policy': 'same-origin',
        'Cross-Origin-Embedder-Policy': 'require-corp',
        'Content-Security-Policy': "default-src 'self'",
        'Content-Encoding': 'gzip',
      },
    });
  };
  const active = worker(version, caches, fetcher);
  await active.install();
  responses.set('/release.json', JSON.stringify({ runtimeId: 'runtime-v2' }));
  assert.equal(await (await active.fetch('/release.json')!).text(), release);
  for (const path of [
    '/sources.html',
    '/sources',
    '/runtime/abc/NOTICES.md',
    '/runtime/abc/LICENSES/COPYING',
    '/no-such-page',
  ]) {
    responses.set(path, `network ${path}`);
    assert.equal(await (await active.fetch(path, 'navigate')!).text(), `network ${path}`, path);
  }
  assert.equal(await (await active.fetch('/release.json', 'navigate')!).text(), release);
  offline = true;
  assert.equal(await (await active.fetch('/docs/pitch', 'navigate')!).text(), help);
  await assert.rejects(active.fetch('/sources', 'navigate')!, /Airplane mode/);
  const page = await active.fetch('/', 'navigate')!;
  assert.equal(await page.text(), html);
  assert.equal(page.headers.get('Cross-Origin-Opener-Policy'), 'same-origin');
  assert.equal(page.headers.get('Cross-Origin-Embedder-Policy'), 'require-corp');
  assert.equal(page.headers.get('Content-Security-Policy'), "default-src 'self'");
  assert.equal(page.headers.get('Content-Type'), 'text/html');
  assert.equal(page.headers.get('Content-Encoding'), null);
  assert.equal(await (await active.fetch('/release.json')!).text(), release);
  assert.equal(active.fetch('/api/v1/sessions'), undefined);
  assert.equal(active.fetch('/api/v1/analyze', 'cors', 'POST'), undefined);
});

test('a corrupted new shell cannot replace the installed application cache', async () => {
  const caches = memoryCacheStorage();
  const previous = await caches.open('vocal-shell-v2:previous');
  await previous.put(new URL('/index.html', origin), new Response('previous app'));
  const version = '2'.repeat(64);
  const inventory = { version, files: [descriptor('/index.html', 'expected')] };
  const candidate = worker(
    version,
    caches,
    async (input) =>
      new Response(
        String(input).endsWith('/shell-manifest.json') ? JSON.stringify(inventory) : 'corrupt!'
      )
  );
  await assert.rejects(candidate.install(), /integrity/);
  assert.equal(await caches.has(`vocal-shell-v2:${version}`), false);
  assert.equal(
    await (await previous.match(new URL('/index.html', origin)))!.text(),
    'previous app'
  );
});
