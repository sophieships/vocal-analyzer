import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { mkdtemp, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { resolve } from 'node:path';
import test from 'node:test';
import { promisify } from 'node:util';
import { digest, inventory, shellVersion } from '../../web/deploy/release.mjs';
import { startPreview } from '../../web/deploy/preview.mjs';
import { assemble, ROOT, writeReleaseFixtures } from '../e2e/release-fixture.mjs';

const check = (...args) =>
  promisify(execFile)(process.execPath, [resolve(ROOT, 'web/deploy/check.mjs'), ...args]);

async function refreshInventories(output) {
  const write = (name, value) => writeFile(resolve(output, name), JSON.stringify(value));
  const shell = JSON.parse(await readFile(resolve(output, 'shell-manifest.json')));
  const assets = await inventory(output);
  shell.files = shell.files.map(({ path }) => {
    const asset = assets.find((file) => '/' + file.path === path);
    assert.ok(asset, path);
    return { ...asset, path };
  });
  await write('shell-manifest.json', { ...shell, version: shellVersion(shell.files) });
  const delivery = JSON.parse(await readFile(resolve(output, 'delivery.json')));
  await write('delivery.json', {
    ...delivery,
    files: (await inventory(output)).filter((file) => file.path !== 'delivery.json'),
  });
}

test('only a previous deployment can supply the Pyodide worker with its original policy', async () => {
  const directory = await mkdtemp(resolve(tmpdir(), 'pages-release-'));
  let preview;
  try {
    const live = await writeReleaseFixtures(resolve(directory, 'live'));
    assert.equal(assemble(live).status, 0);
    const path = (name) => resolve(live.output, name);
    await rename(path('assets/acoustic-worker'), path('assets/pyodide-worker'));
    const shell = await readFile(path('shell-manifest.json'), 'utf8');
    await writeFile(
      path('shell-manifest.json'),
      shell.replace('acoustic-worker/', 'pyodide-worker/')
    );
    await refreshInventories(live.output);
    preview = await startPreview({ dir: live.output });
    await assert.rejects(
      check('--url', preview.url, '--save', resolve(directory, 'wrong-policy')),
      /Pyodide worker policy/
    );
    await preview.close();
    const headers = await readFile(path('_headers'), 'utf8');
    await writeFile(
      path('_headers'),
      headers +
        `/assets/pyodide-worker/*
  ! Content-Security-Policy
  Content-Security-Policy: default-src 'self'; script-src 'self' blob: 'unsafe-eval' 'wasm-unsafe-eval'; connect-src 'self'; object-src 'none'; base-uri 'self'
`
    );
    await refreshInventories(live.output);
    preview = await startPreview({ dir: live.output });
    await assert.rejects(check('--url', preview.url), /Unexpected Pyodide worker/);
    const saved = resolve(directory, 'saved');
    await check('--url', preview.url, '--save', saved);
    const worker = 'assets/pyodide-worker/acoustic.worker.js';
    assert.equal(await digest(resolve(saved, worker)), await digest(path(worker)));
  } finally {
    await preview?.close();
    await rm(directory, { recursive: true, force: true });
  }
});

test('a live deployment without transfer sizes is saved as the previous release, and is refused as a release to publish', async () => {
  const directory = await mkdtemp(resolve(tmpdir(), 'pages-release-'));
  let preview;
  try {
    const live = await writeReleaseFixtures(resolve(directory, 'live'));
    assert.equal(assemble(live).status, 0);
    const descriptor = resolve(live.output, 'release.json');
    const { runtimeTransferBytes, ...release } = JSON.parse(await readFile(descriptor));
    await writeFile(descriptor, JSON.stringify(release));
    await refreshInventories(live.output);
    await assert.rejects(
      check('--dir', live.output),
      /Runtime transfer sizes name the downloaded files/
    );
    preview = await startPreview({ dir: live.output });
    await assert.rejects(
      check('--url', preview.url),
      /Runtime transfer sizes name the downloaded files/
    );
    const saved = resolve(directory, 'saved');
    await check('--url', preview.url, '--save', saved);
    const next = {
      ...(await writeReleaseFixtures(resolve(directory, 'next'), {
        runtimeId: 'next-runtime',
        fill: 7,
      })),
      previous: saved,
    };
    const assembled = assemble(next);
    assert.equal(assembled.status, 0, assembled.stderr);
    const old = JSON.parse(await readFile(resolve(live.output, 'release.json')));
    assert.equal(
      await digest(resolve(next.output, old.runtimeManifestUrl.slice(1))),
      await digest(resolve(live.output, old.runtimeManifestUrl.slice(1)))
    );
    await check('--dir', next.output);
  } finally {
    await preview?.close();
    await rm(directory, { recursive: true, force: true });
  }
});
