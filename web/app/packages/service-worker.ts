/// <reference lib="webworker" />
import { applicationMode } from '../application/mode';
import { packageCache, packageRequest } from './cache';
import { fetchVerifiedAsset, parseShellManifest } from './manifest';

// eslint-disable-next-line no-restricted-syntax -- ServiceWorker global scope boundary
const scope = globalThis as unknown as ServiceWorkerGlobalScope;
const version = new URL(scope.location.href).searchParams.get('version');
const SHELL_PREFIX = 'vocal-shell-v2:';
const shellName = `${SHELL_PREFIX}${version}`;
const inventoryUrl = new URL('/shell-manifest.json', scope.location.origin).href;
const revokedUrl = new URL('/revoked-releases.json', scope.location.origin).href;

// A deployment lists the shell versions of broken releases in /revoked-releases.json. A worker
// installed from a listed release unregisters and reloads its pages, which then load the
// deployed release from the network and register its worker. This recovery does not depend
// on the revoked release's page code, which may fail before it can register an update. The
// navigation has already been answered from the installed shell; when the list cannot be
// fetched (offline) or is absent, nothing changes.
async function leaveIfRevoked(): Promise<void> {
  const response = await fetch(revokedUrl, { cache: 'no-store' });
  if (response.status === 404) return;
  if (!response.ok) throw new Error(`Revoked release list unavailable (${response.status})`);
  const revoked = ((await response.json()) as { shellVersions?: unknown }).shellVersions;
  if (!Array.isArray(revoked)) throw new Error('Invalid revoked release list');
  if (!revoked.includes(version)) return;
  await scope.registration.unregister();
  for (const client of await scope.clients.matchAll({ type: 'window' }))
    await client.navigate(client.url);
}

scope.addEventListener('install', (event) => {
  if (applicationMode === 'http') {
    // Replace the legacy cache-first worker while its pages are still open.
    event.waitUntil(scope.skipWaiting());
    return;
  }
  event.waitUntil(
    (async () => {
      if (!version) throw new Error('Missing application shell version');
      const response = await fetch(inventoryUrl, { cache: 'no-store' });
      if (!response.ok) throw new Error('Application shell inventory unavailable');
      const inventory = parseShellManifest(await response.json());
      if (inventory.version !== version)
        throw new Error('Application shell changed during installation');
      const cache = await caches.open(shellName);
      try {
        for (const asset of inventory.files) {
          const url = new URL(asset.path, scope.location.origin);
          if (url.origin !== scope.location.origin)
            throw new Error('Shell assets must share the application origin');
          let headers = new Headers();
          const data = await fetchVerifiedAsset(inventoryUrl, asset, {
            onHeaders: (value) => {
              headers = value;
            },
          });
          headers.delete('Content-Encoding');
          headers.set('Content-Length', String(data.byteLength));
          await cache.put(url, new Response(data as Uint8Array<ArrayBuffer>, { headers }));
        }
        await cache.put(
          inventoryUrl,
          new Response(JSON.stringify(inventory), {
            headers: { 'Content-Type': 'application/json' },
          })
        );
      } catch (error) {
        await caches.delete(shellName);
        throw error;
      }
    })()
  );
});

scope.addEventListener('activate', (event) => {
  // Browser releases keep their verified shell until the previous release's tabs close.
  event.waitUntil(
    (async () => {
      for (const name of await caches.keys()) {
        if (name.startsWith(SHELL_PREFIX) && (applicationMode === 'http' || name !== shellName))
          await caches.delete(name);
      }
      await scope.clients.claim();
    })()
  );
});

// A page that loaded without the worker asks the active worker to control it.
scope.addEventListener('message', (event) => {
  if ((event.data as { type?: unknown } | null)?.type === 'claim')
    event.waitUntil(scope.clients.claim());
});

scope.addEventListener('fetch', (event) => {
  // Installed navigation needs the current server's headers, including on a warm reload.
  if (applicationMode === 'http') return;
  const request = event.request;
  const url = new URL(request.url);
  if (
    request.method !== 'GET' ||
    url.origin !== scope.location.origin ||
    url.pathname.startsWith('/api/')
  )
    return;
  const installed = packageRequest(url);
  if (installed) {
    event.respondWith(
      (async () => {
        if (!(await caches.has(packageCache(installed.id))))
          return new Response('Package is not installed', { status: 404 });
        const cache = await caches.open(packageCache(installed.id));
        if (!(await cache.match(new URL('manifest.json', installed.base))))
          return new Response('Package installation is incomplete', { status: 404 });
        return (
          (await cache.match(request)) ?? new Response('Package asset is missing', { status: 404 })
        );
      })()
    );
    return;
  }
  const entryPoint =
    request.mode === 'navigate' && (url.pathname === '/' || url.pathname === '/index.html');
  if (entryPoint) event.waitUntil(leaveIfRevoked());
  event.respondWith(
    (async () => {
      const cache = await caches.open(shellName);
      if (url.pathname === '/release.json') {
        return (
          (await cache.match(request)) ??
          new Response('Release is absent from this application shell', { status: 503 })
        );
      }
      if (url.href === inventoryUrl) {
        try {
          const response = await fetch(request);
          if (response.ok) {
            return response;
          }
        } catch {
          /* Offline startup uses the active shell's verified inventory. */
        }
        return (
          (await cache.match(request)) ??
          new Response('Offline release unavailable', { status: 503 })
        );
      }
      if (request.mode === 'navigate') {
        // Only the application's own entry points open the shell. Source, notice, license and
        // unknown paths go to the network, so they show their own content or the site's 404 page.
        if (entryPoint) {
          return (await cache.match(new URL('/index.html', url))) ?? fetch(request);
        }
        if (url.pathname === '/docs' || url.pathname.startsWith('/docs/')) {
          const path = url.pathname.replace(/\/$/, '');
          const document =
            path === '/docs' ? '/docs/index.html' : path.endsWith('.html') ? path : `${path}.html`;
          return (await cache.match(new URL(document, url))) ?? fetch(request);
        }
      }
      return (await cache.match(request)) ?? fetch(request);
    })()
  );
});
