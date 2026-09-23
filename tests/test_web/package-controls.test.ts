import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import '../web_golden/worker-url.mjs';
import { PackageInstaller, type PackageEnvironment } from '../../web/app/packages/installer';
import type { ModelManifest } from '../../web/app/packages/manifest';
import { memoryCacheStorage } from './browser-cache-fixture';
import { memoryLocks } from './web-locks-fixture';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))('jsdom');

const contents = new TextEncoder().encode('verified runtime bytes');
const manifest: ModelManifest = {
  schema_version: 1, kind: 'model', package_id: 'runtime-model', version: '1',
  versions: { model: '1' }, required_capabilities: ['webassembly'],
  assets: [{ path: 'model.bin', sha256: createHash('sha256').update(contents).digest('hex'), size_bytes: contents.byteLength }],
};

async function installedPackage(t: { after(fn: () => void): void }) {
  const original = globalThis.fetch;
  globalThis.fetch = async input => String(input).endsWith('manifest.json')
    ? new Response(JSON.stringify(manifest)) : new Response(contents);
  t.after(() => { globalThis.fetch = original; });
  const environment: PackageEnvironment = {
    origin: 'https://app.test', capabilities: new Set(['cache-storage', 'crypto-subtle', 'web-locks', 'webassembly', 'worker']),
    estimate: async () => ({ usage: 0, quota: 1_000_000 }), caches: memoryCacheStorage(), locks: memoryLocks(),
  };
  const installer = new PackageInstaller(environment);
  const { id } = await installer.install('https://app.test/runtime/manifest.json');
  return { installer, id };
}

function page(t: { after(fn: () => void): void }) {
  const { window } = new JSDOM('<body></body>', { url: 'https://app.test/#settings' });
  const previous = globalThis.document;
  globalThis.document = window.document;
  t.after(() => { globalThis.document = previous; });
  return window.document as Document;
}

const settle = async () => { for (let i = 0; i < 12; i++) await new Promise(resolve => setImmediate(resolve)); };

test('removal waits only for the analysis or live recording that holds the package, not for a reload', async t => {
  const document = page(t);
  const { installer, id } = await installedPackage(t);
  const { createPackageControls } = await import('../../web/app/packages/controls');
  let changes = 0;
  const controls = createPackageControls({ id, manifestUrl: 'https://app.test/runtime/manifest.json', title: 'Analysis runtime', installer, onChange: () => { changes++; } });
  document.body.append(controls);
  await settle();
  const status = controls.querySelector('p[role=status]')!;
  const remove = [...controls.querySelectorAll('button')].find(button => button.textContent === 'Remove package')!;

  // An analysis or a live recording holds a lease on the runtime package while it runs.
  const lease = await installer.acquire(id);
  remove.click();
  await settle();
  assert.match(status.textContent!, /in use by an analysis, a live recording or a download in this tab or another Vocal Analyzer tab/);
  assert.ok(await installer.status(id), 'the package stays installed while it is in use');
  assert.equal(changes, 0);

  lease.release();
  await settle();
  remove.click();
  await settle();
  assert.equal(await installer.status(id), null);
  assert.equal(status.textContent, 'Ready to install');
  assert.equal(changes, 1);
});

test('a package without an install source offers removal only', async t => {
  const document = page(t);
  const { installer, id } = await installedPackage(t);
  const { createPackageControls } = await import('../../web/app/packages/controls');
  const controls = createPackageControls({ id, title: 'Model package runtime-model (version 1)', installer });
  document.body.append(controls);
  await settle();
  const visible = () => [...controls.querySelectorAll('button')].filter(button => !button.hidden).map(button => button.textContent);
  assert.deepEqual(visible(), ['Remove package']);
  [...controls.querySelectorAll('button')].find(button => button.textContent === 'Remove package')!.click();
  await settle();
  assert.equal(await installer.status(id), null);
  assert.deepEqual(visible(), []);
  assert.equal(controls.querySelector('p[role=status]')!.textContent, 'Removed');
});
