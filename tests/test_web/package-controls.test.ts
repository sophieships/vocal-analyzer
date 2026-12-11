import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import '../web_golden/worker-url.mjs';
import { PackageInstaller, type InstalledPackage } from '../../web/app/packages/installer';
import type { PackageEnvironment } from '../../web/app/packages/environment';
import type { ModelManifest } from '../../web/app/packages/manifest';
import { memoryCacheStorage } from './browser-cache-fixture';
import { memoryLocks } from './web-locks-fixture';
import { environment } from './package-installer-fixture';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))(
  'jsdom'
);

const contents = new TextEncoder().encode('verified runtime bytes');
const manifest: ModelManifest = {
  schema_version: 1,
  kind: 'model',
  package_id: 'runtime-model',
  version: '1',
  versions: { model: '1' },
  required_capabilities: ['webassembly'],
  assets: [
    {
      path: 'model.bin',
      sha256: createHash('sha256').update(contents).digest('hex'),
      size_bytes: contents.byteLength,
    },
  ],
};

async function installedPackage(t: { after(fn: () => void): void }) {
  const original = globalThis.fetch;
  globalThis.fetch = async (input) =>
    String(input).endsWith('manifest.json')
      ? new Response(JSON.stringify(manifest))
      : new Response(contents);
  t.after(() => {
    globalThis.fetch = original;
  });
  const environment: PackageEnvironment = {
    origin: 'https://app.test',
    capabilities: new Set(['cache-storage', 'crypto-subtle', 'web-locks', 'webassembly', 'worker']),
    estimate: async () => ({ usage: 0, quota: 1_000_000 }),
    caches: memoryCacheStorage(),
    locks: memoryLocks(),
    channel: null,
  };
  const installer = new PackageInstaller(environment);
  const { id } = await installer.install('https://app.test/runtime/manifest.json');
  return { installer, id };
}

/** Lets registerPackageWorker() finish, as on a page its active worker already controls. */
function controlledPage(t: { after(fn: () => void): void }) {
  const original = globalThis.fetch;
  const shell = {
    version: 'a'.repeat(64),
    files: [{ path: '/index.html', sha256: 'b'.repeat(64), size_bytes: 1 }],
  };
  globalThis.fetch = async () => new Response(JSON.stringify(shell));
  Object.defineProperty(globalThis, 'location', {
    configurable: true,
    value: new URL('https://app.test/'),
  });
  Object.defineProperty(navigator, 'serviceWorker', {
    configurable: true,
    value: {
      register: async () => ({ active: {} }),
      ready: Promise.resolve({ active: {} }),
      controller: {},
    },
  });
  t.after(() => {
    globalThis.fetch = original;
    Reflect.deleteProperty(navigator, 'serviceWorker');
    Reflect.deleteProperty(globalThis, 'location');
  });
}

function page(t: { after(fn: () => void): void }) {
  const { window } = new JSDOM('<body></body>', { url: 'https://app.test/#settings' });
  const previous = globalThis.document;
  globalThis.document = window.document;
  t.after(() => {
    globalThis.document = previous;
  });
  return window.document as Document;
}

// The controls read package status through real SHA-256 digests, which finish on another thread
// after an unknown number of event-loop turns, so tests wait for the state they expect.
async function until(condition: () => boolean | Promise<boolean>, what: string) {
  const deadline = Date.now() + 5000;
  while (!(await condition())) {
    if (Date.now() > deadline) throw new Error(`Timed out waiting for ${what}`);
    await new Promise((resolve) => setTimeout(resolve, 5));
  }
}

test('removal succeeds after the package lease is released', async (t) => {
  const document = page(t);
  const { installer, id } = await installedPackage(t);
  const { createPackageControls } = await import('../../web/app/packages/controls');
  let changes = 0;
  const { element: controls } = createPackageControls({
    id,
    manifestUrl: 'https://app.test/runtime/manifest.json',
    title: 'Analyzer',
    installer,
    onChange: () => {
      changes++;
    },
  });
  document.body.append(controls);
  const remove = [...controls.querySelectorAll('button')].find(
    (button) => button.textContent === 'Remove'
  )!;
  await until(() => !remove.hidden, 'the installed package to show its Remove button');
  const status = controls.querySelector('p[role=status]')!;

  const lease = await installer.acquire(id);
  remove.click();
  await until(() => /in use/.test(status.textContent!), 'the in-use message');
  assert.match(
    status.textContent!,
    /in use by an analysis or a download in this tab or another Vocal Analyzer tab/
  );
  assert.ok(await installer.status(id), 'the package stays installed while it is in use');
  assert.equal(changes, 0);

  lease.release();
  await until(
    () => remove.getAttribute('aria-disabled') !== 'true',
    'Remove to be available again'
  );
  remove.click();
  await until(async () => (await installer.status(id)) === null, 'the package to be removed');
  await until(
    () => status.textContent === 'Ready to install',
    'the controls to show the removed state'
  );
  assert.equal(await installer.status(id), null);
  assert.equal(status.textContent, 'Ready to install');
  assert.equal(changes, 1);
});

test('a package without an install source offers removal only', async (t) => {
  const document = page(t);
  const { installer, id } = await installedPackage(t);
  const { createPackageControls } = await import('../../web/app/packages/controls');
  const { element: controls } = createPackageControls({
    id,
    title: 'Model runtime-model (version 1)',
    installer,
  });
  document.body.append(controls);
  const visible = () =>
    [...controls.querySelectorAll('button')]
      .filter((button) => !button.hidden)
      .map((button) => button.textContent);
  await until(
    () => visible().includes('Remove'),
    'the installed package to show its Remove button'
  );
  assert.deepEqual(visible(), ['Remove']);
  [...controls.querySelectorAll('button')]
    .find((button) => button.textContent === 'Remove')!
    .click();
  await until(
    () => controls.querySelector('p[role=status]')!.textContent === 'Removed',
    'the removed state'
  );
  assert.equal(await installer.status(id), null);
  assert.deepEqual(visible(), []);
  assert.equal(controls.querySelector('p[role=status]')!.textContent, 'Removed');
});

test('a status read that began before a removal and finishes after it does not bring back the installed state', async (t) => {
  const document = page(t);
  // The first read began while the package was still stored and is still verifying it; every
  // later read sees the package gone.
  let finishFirstRead!: (installed: InstalledPackage) => void;
  const firstRead = new Promise<InstalledPackage>((resolve) => {
    finishFirstRead = resolve;
  });
  let reads = 0;
  const installer = new PackageInstaller(environment());
  t.mock.method(installer, 'status', async () => (++reads === 1 ? firstRead : null));
  t.mock.method(installer, 'remove', async () => {});
  const { createPackageControls } = await import('../../web/app/packages/controls');
  const { element: controls } = createPackageControls({
    id: 'runtime-model',
    manifestUrl: 'https://app.test/runtime/manifest.json',
    title: 'Analyzer',
    installer,
  });
  document.body.append(controls);
  const status = controls.querySelector('p[role=status]')!;
  const button = (name: string) =>
    [...controls.querySelectorAll('button')].find((item) => item.textContent === name)!;

  button('Remove').click();
  await until(() => status.textContent === 'Ready to install', 'the removed state');
  finishFirstRead({
    id: 'runtime-model',
    manifestUrl: 'https://app.test/runtime/manifest.json',
    manifest,
    manifestSha256: 'a'.repeat(64),
  });
  await new Promise((resolve) => setTimeout(resolve, 20));

  assert.equal(reads, 2);
  assert.equal(status.textContent, 'Ready to install');
  assert.equal(button('Remove').hidden, true);
  assert.equal(button('Install').hidden, false);
});

test('a failed install says the download failed in plain words and offers Retry', async (t) => {
  const document = page(t);
  controlledPage(t);
  const installer = new PackageInstaller(environment());
  t.mock.method(installer, 'status', async () => null);
  t.mock.method(installer, 'install', async () => {
    throw new Error('Package manifest download failed (404)');
  });
  const logged: unknown[][] = [];
  t.mock.method(console, 'error', (...args: unknown[]) => {
    logged.push(args);
  });
  const { createPackageControls } = await import('../../web/app/packages/controls');
  const { element: controls, ready } = createPackageControls({
    id: 'runtime-model',
    manifestUrl: 'https://app.test/runtime/manifest.json',
    title: 'Analyzer',
    installer,
  });
  document.body.append(controls);
  await ready;
  const status = controls.querySelector('p[role=status]')!;
  const install = [...controls.querySelectorAll('button')].find(
    (button) => button.textContent === 'Install'
  )!;

  install.click();
  await until(() => install.textContent === 'Retry', 'the Retry button');
  assert.equal(
    status.textContent,
    'The download failed. Check your connection and free space, then press Retry.'
  );
  assert.equal(install.hidden, false);
  assert.notEqual(install.getAttribute('aria-disabled'), 'true');
  assert.equal(logged.length, 1, 'the original error goes to the console for a developer');
  assert.equal((logged[0]![1] as Error).message, 'Package manifest download failed (404)');
});

test('an install the browser cannot support names the browsers to use and offers no Retry; a worker that missed the page asks for a reload', async (t) => {
  const document = page(t);
  controlledPage(t);
  const { PackageUnsupportedError, WorkerControlError } = await import(
    '../../web/app/packages/errors'
  );
  t.mock.method(console, 'error', () => {});
  const { createPackageControls } = await import('../../web/app/packages/controls');
  const failWith = async (error: Error) => {
    const installer = new PackageInstaller(environment());
    t.mock.method(installer, 'status', async () => null);
    t.mock.method(installer, 'install', async () => {
      throw error;
    });
    const { element: controls, ready } = createPackageControls({
      id: 'runtime-model',
      manifestUrl: 'https://app.test/runtime/manifest.json',
      title: 'Analyzer',
      installer,
    });
    document.body.append(controls);
    await ready;
    const install = [...controls.querySelectorAll('button')].find(
      (button) => button.textContent === 'Install'
    )!;
    install.click();
    await until(() => install.textContent === 'Retry', 'the end of the install');
    return {
      status: controls.querySelector('p[role=status]')!.textContent,
      retryShown: !install.hidden,
    };
  };

  assert.deepEqual(await failWith(new PackageUnsupportedError('Package requires wasm-simd')), {
    status:
      'This browser cannot install this download. Use a current version of Chrome, Firefox or Safari.',
    retryShown: false,
  });
  assert.deepEqual(await failWith(new WorkerControlError()), {
    status: 'Reload the page, then press Install.',
    retryShown: true,
  });
});
