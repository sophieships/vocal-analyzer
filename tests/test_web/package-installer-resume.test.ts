import assert from 'node:assert/strict';
import test from 'node:test';
import { PackageInstaller } from '../../web/app/packages/installer';
import { packageCache } from '../../web/app/packages/cache';
import { environment, fourAssetModel, remote, serveModel } from './package-installer-fixture';

// A download that stops, fails or is cancelled part way, and the download that follows it.

test('a retry after a failed download fetches only the assets that were not stored', async (t) => {
  const { model, files } = fourAssetModel();
  const served = serveModel(t, model, files);
  const installer = new PackageInstaller(environment());
  served.fails.add('a3.bin');
  await assert.rejects(installer.install(remote), /Network connection lost/);
  assert.equal(await installer.status('voice-model@1'), null);
  assert.deepEqual(served.fetched, ['a1.bin', 'a2.bin', 'a3.bin']);
  // a1 and a2 hold 8 bytes each and are stored, so 16 of the 32 bytes remain to download.
  assert.equal(await installer.downloadSize(remote), 16);

  served.fails.clear();
  served.fetched.length = 0;
  const received: number[] = [];
  await installer.install(remote, {
    onProgress: (progress) => received.push(progress.receivedBytes),
  });
  assert.deepEqual(served.fetched, ['a3.bin', 'a4.bin']);
  // a1 and a2 hold 8 bytes each, so the resumed download starts at 16 of 32 bytes.
  assert.equal(received[0], 16);
  const lease = await installer.acquire('voice-model@1');
  for (const path of ['a1.bin', 'a2.bin', 'a3.bin', 'a4.bin'])
    assert.equal(
      new TextDecoder().decode(await lease.readAsset(path)),
      `${path.slice(0, 2)} bytes`
    );
  lease.release();
});

test('with transfer sizes the download size and progress count the bytes the host sends, not the stored bytes', async (t) => {
  const { model, files } = fourAssetModel();
  const served = serveModel(t, model, files);
  const installer = new PackageInstaller(environment());
  // Each asset stores 8 bytes; the host sends a1 to a4 in 2, 2, 3 and 5 bytes.
  const transferBytes = { 'a1.bin': 2, 'a2.bin': 2, 'a3.bin': 3, 'a4.bin': 5 };
  assert.equal(await installer.downloadSize(remote, { transferBytes }), 12);
  served.fails.add('a3.bin');
  await assert.rejects(installer.install(remote, { transferBytes }), /Network connection lost/);
  // a1 and a2 are stored, so a3 and a4 remain: 8 of the 12 bytes sent.
  assert.equal(await installer.downloadSize(remote, { transferBytes }), 8);
  served.fails.clear();
  const received: Array<[number, number]> = [];
  await installer.install(remote, {
    transferBytes,
    onProgress: (progress) => {
      if (progress.state === 'downloading' || progress.state === 'installed')
        received.push([progress.receivedBytes, progress.totalBytes]);
    },
  });
  // a3 starts at 4, its 8 stored bytes count as its 3 sent; a4 starts at 7 and ends at 12.
  assert.deepEqual(received, [
    [4, 12],
    [7, 12],
    [7, 12],
    [12, 12],
    [12, 12],
  ]);
});

test('a retry downloads a stored asset again when it no longer verifies', async (t) => {
  const { model, files } = fourAssetModel();
  const served = serveModel(t, model, files);
  const env = environment();
  const installer = new PackageInstaller(env);
  served.fails.add('a3.bin');
  await assert.rejects(installer.install(remote), /Network connection lost/);
  const cache = await env.caches.open(packageCache('voice-model@1'));
  await cache.put(
    'https://app.test/runtime-packages/voice-model%401/a1.bin',
    new Response('a9 bytes')
  );

  served.fails.clear();
  served.fetched.length = 0;
  await installer.install(remote);
  assert.deepEqual(served.fetched, ['a1.bin', 'a3.bin', 'a4.bin']);
  const lease = await installer.acquire('voice-model@1');
  assert.equal(new TextDecoder().decode(await lease.readAsset('a1.bin')), 'a1 bytes');
  lease.release();
});

test('a cancelled download, or a release with another manifest, starts again from nothing', async (t) => {
  const first = fourAssetModel('a');
  const served = serveModel(t, first.model, first.files);
  const env = environment();
  const installer = new PackageInstaller(env);
  served.fails.add('a3.bin');
  await assert.rejects(
    installer.install(remote, { packageId: 'voice-model@1', expectedManifestSha256: first.sha256 }),
    /Network connection lost/
  );

  const second = fourAssetModel('b');
  const next = serveModel(t, second.model, second.files);
  await installer.install(remote, {
    packageId: 'voice-model@1',
    expectedManifestSha256: second.sha256,
  });
  assert.deepEqual(next.fetched, ['b1.bin', 'b2.bin', 'b3.bin', 'b4.bin']);
  const cache = await env.caches.open(packageCache('voice-model@1'));
  assert.equal(
    await cache.match('https://app.test/runtime-packages/voice-model%401/a1.bin'),
    undefined
  );

  await installer.remove('voice-model@1');
  const third = serveModel(t, first.model, first.files);
  const abort = new AbortController();
  await assert.rejects(
    installer.install(remote, {
      signal: abort.signal,
      onProgress: (progress) => {
        if (progress.receivedBytes >= 16) abort.abort();
      },
    }),
    { name: 'AbortError' }
  );
  assert.equal(await env.caches.has(packageCache('voice-model@1')), false);
  third.fetched.length = 0;
  await installer.install(remote);
  assert.deepEqual(third.fetched, ['a1.bin', 'a2.bin', 'a3.bin', 'a4.bin']);
});
