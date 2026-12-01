import assert from 'node:assert/strict';
import { execFile, spawnSync } from 'node:child_process';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { resolve } from 'node:path';
import test from 'node:test';
import { promisify } from 'node:util';
import {
  checkLimits,
  digest,
  inventory,
  localPath,
  MAX_FILE_BYTES,
  shellVersion,
} from '../../web/deploy/release.mjs';
import { startPreview } from '../../web/deploy/preview.mjs';
import {
  APP_LICENSE,
  assemble,
  DATA_NOTICES,
  LICENSE,
  NOTICES,
  writeReleaseFixtures,
  writeSpeakerPackageFixture,
} from '../e2e/release-fixture.mjs';

const root = resolve(import.meta.dirname, '../..');
const execFileAsync = promisify(execFile);
function command(script, args) {
  return spawnSync(process.execPath, [resolve(root, 'web/deploy', script), ...args], {
    encoding: 'utf8',
  });
}

test('Pages limits reject oversized assets and unsafe paths', () => {
  checkLimits([{ path: 'exact.wasm', size_bytes: MAX_FILE_BYTES }]);
  assert.throws(
    () => checkLimits([{ path: 'large.wasm', size_bytes: MAX_FILE_BYTES + 1 }]),
    /exceeds Pages/
  );
  assert.throws(() => checkLimits(Array(20_001).fill({ size_bytes: 1 })), /files exceeds/);
  assert.throws(() => localPath('/release', '../secret'), /Invalid release path/);
});

test('release.json gives the bytes the host sends for each runtime file: WebAssembly compressed, archives as stored', async () => {
  const directory = await mkdtemp(resolve(tmpdir(), 'pages-release-'));
  try {
    // 1,000 repeated bytes: Brotli sends the WebAssembly in 11 bytes; Pages sends wheels and zips unchanged.
    const { app, runtime, docs, output } = await writeReleaseFixtures(directory, {
      assetBytes: 1000,
    });
    const assembled = command('assemble.mjs', [
      '--app-dir',
      app,
      '--runtime-dir',
      runtime,
      '--docs-dir',
      docs,
      '--output',
      output,
    ]);
    assert.equal(assembled.status, 0, assembled.stderr);
    const release = JSON.parse(await readFile(resolve(output, 'release.json')));
    assert.deepEqual(release.runtimeTransferBytes, {
      'pyodide/pyodide.asm.wasm': 11,
      'wheel.whl': 1000,
      'application.zip': 1000,
    });
    const checked = command('check.mjs', ['--dir', output]);
    assert.equal(checked.status, 0, checked.stderr);
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});

test('assembly refuses an app build without the data notices the Sources page links', async () => {
  const directory = await mkdtemp(resolve(tmpdir(), 'pages-release-'));
  try {
    const { app, runtime, docs, output } = await writeReleaseFixtures(directory, {
      dataNotices: false,
    });
    const assembled = command('assemble.mjs', [
      '--app-dir',
      app,
      '--runtime-dir',
      runtime,
      '--docs-dir',
      docs,
      '--output',
      output,
    ]);
    assert.notEqual(assembled.status, 0);
    assert.match(assembled.stderr, /App build has no licenses\/DATA-NOTICES\.md/);
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});

test('static assembly verifies runtime and reconstructs source parts without changing its manifest', async () => {
  const directory = await mkdtemp(resolve(tmpdir(), 'pages-release-'));
  try {
    const { app, runtime, docs, output } = await writeReleaseFixtures(directory, {
      sourceBytes: MAX_FILE_BYTES + 1,
    });
    const args = [
      '--app-dir',
      app,
      '--runtime-dir',
      runtime,
      '--docs-dir',
      docs,
      '--output',
      output,
    ];
    const assembled = command('assemble.mjs', args);
    assert.equal(assembled.status, 0, assembled.stderr);
    const release = JSON.parse(await readFile(resolve(output, 'release.json')));
    assert.equal(release.source.parts.length, 2);
    const shell = JSON.parse(await readFile(resolve(output, 'shell-manifest.json')));
    assert.equal(
      shell.files.find((file) => file.path === '/release.json').sha256,
      await digest(resolve(output, 'release.json'))
    );
    assert.equal(
      shell.files.find((file) => file.path === '/docs/pitch.html').sha256,
      await digest(resolve(docs, 'pitch.html'))
    );
    assert.match(
      await readFile(resolve(output, 'docs/index.html'), 'utf8'),
      /href="\/docs\/pitch"/
    );
    const sources = await readFile(resolve(output, 'sources.html'), 'utf8');
    const runtimeBase = release.runtimeManifestUrl.slice(0, -'/manifest.json'.length);
    for (const [href, content] of [
      [release.noticesUrl, NOTICES],
      [`${runtimeBase}/LICENSES/fixture/COPYING`, LICENSE],
      ['/licenses/fixture-LICENSE.txt', APP_LICENSE],
      ['/licenses/DATA-NOTICES.md', DATA_NOTICES],
    ]) {
      assert.ok(sources.includes(`href="${href}"`), `sources.html links ${href}`);
      assert.equal(await readFile(resolve(output, href.slice(1)), 'utf8'), content);
    }
    const checked = command('check.mjs', ['--dir', output]);
    assert.equal(checked.status, 0, checked.stderr);
    assert.notEqual(command('assemble.mjs', args).status, 0, 'existing output must survive');
    await writeFile(resolve(runtime, 'wheel.whl'), 'tampered');
    const rejected = command('assemble.mjs', [
      ...args.slice(0, -1),
      resolve(directory, 'tampered'),
    ]);
    assert.notEqual(rejected.status, 0);
    assert.match(rejected.stderr, /Runtime checksum mismatch/);
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});

test('a release keeps the previous release runtime, its source parts and its revocations', async () => {
  const directory = await mkdtemp(resolve(tmpdir(), 'pages-release-'));
  try {
    const first = await writeReleaseFixtures(resolve(directory, 'first'));
    assert.equal(assemble(first).status, 0);
    const second = {
      ...(await writeReleaseFixtures(resolve(directory, 'second'), {
        runtimeId: 'next-runtime',
        fill: 7,
      })),
      previous: first.output,
    };
    const assembled = assemble(second);
    assert.equal(assembled.status, 0, assembled.stderr);
    const old = JSON.parse(await readFile(resolve(first.output, 'release.json')));
    const current = JSON.parse(await readFile(resolve(second.output, 'release.json')));
    assert.notEqual(current.runtimeManifestUrl, old.runtimeManifestUrl);
    for (const path of [
      old.runtimeManifestUrl,
      old.noticesUrl,
      ...old.source.parts.map((part) => part.url),
    ]) {
      assert.equal(
        await digest(resolve(second.output, path.slice(1))),
        await digest(resolve(first.output, path.slice(1))),
        path
      );
    }
    const checked = command('check.mjs', ['--dir', second.output]);
    assert.equal(checked.status, 0, checked.stderr);
    const preview = await startPreview({ dir: second.output });
    try {
      const notices = await fetch(`${preview.url}${old.noticesUrl}`);
      assert.equal(notices.headers.get('content-type'), 'text/plain; charset=utf-8');
      assert.match(
        await (await fetch(`${preview.url}/sources`)).text(),
        new RegExp(old.source.parts[0].sha256)
      );
    } finally {
      await preview.close();
    }
    const revoked = 'a'.repeat(64);
    const third = {
      ...(await writeReleaseFixtures(resolve(directory, 'third'))),
      previous: second.output,
      revoke: [revoked],
    };
    assert.equal(assemble(third).status, 0);
    const fourth = {
      ...(await writeReleaseFixtures(resolve(directory, 'fourth'))),
      previous: third.output,
    };
    assert.equal(assemble(fourth).status, 0);
    assert.deepEqual(
      JSON.parse(await readFile(resolve(fourth.output, 'revoked-releases.json'))).shellVersions,
      [revoked]
    );
    assert.match(
      assemble({ ...(await writeReleaseFixtures(resolve(directory, 'fifth'))), revoke: ['latest'] })
        .stderr,
      /Invalid revoked shell version/
    );
    await writeFile(
      resolve(first.output, old.runtimeManifestUrl.replace('manifest.json', 'wheel.whl').slice(1)),
      'tampered'
    );
    const rejected = assemble({ ...second, output: resolve(directory, 'tampered') });
    assert.notEqual(rejected.status, 0);
    assert.match(rejected.stderr, /Unverified runtime file: wheel.whl/);
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});

test('the next release carries forward the runtime and revocations of a copy saved from the live deployment', async () => {
  const directory = await mkdtemp(resolve(tmpdir(), 'pages-release-'));
  let preview;
  try {
    const revoked = 'b'.repeat(64);
    const live = { ...(await writeReleaseFixtures(resolve(directory, 'live'))), revoke: [revoked] };
    assert.equal(assemble(live).status, 0);
    preview = await startPreview({ dir: live.output });
    const saved = resolve(directory, 'saved');
    // check.mjs runs asynchronously: this process also serves the preview it requests.
    await execFileAsync(process.execPath, [
      resolve(root, 'web/deploy/check.mjs'),
      '--url',
      preview.url,
      '--save',
      saved,
    ]);
    await assert.rejects(
      execFileAsync(process.execPath, [
        resolve(root, 'web/deploy/check.mjs'),
        '--url',
        preview.url,
        '--save',
        saved,
      ]),
      /EEXIST/
    );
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
    for (const path of [
      old.runtimeManifestUrl,
      old.noticesUrl,
      ...old.source.parts.map((part) => part.url),
    ]) {
      assert.equal(
        await digest(resolve(next.output, path.slice(1))),
        await digest(resolve(live.output, path.slice(1))),
        path
      );
    }
    assert.deepEqual(
      JSON.parse(await readFile(resolve(next.output, 'revoked-releases.json'))).shellVersions,
      [revoked]
    );
    const checked = command('check.mjs', ['--dir', next.output]);
    assert.equal(checked.status, 0, checked.stderr);
  } finally {
    await preview?.close();
    await rm(directory, { recursive: true, force: true });
  }
});

// Rewrites an assembled release as the first one was published: release.json without transfer
// sizes, and the inventories that pin it.
async function withoutTransferSizes(output) {
  const write = (name, value) => writeFile(resolve(output, name), JSON.stringify(value));
  const { runtimeTransferBytes, ...release } = JSON.parse(
    await readFile(resolve(output, 'release.json'))
  );
  await write('release.json', release);
  const shell = JSON.parse(await readFile(resolve(output, 'shell-manifest.json')));
  const pinned = (await inventory(output)).find((file) => file.path === 'release.json');
  Object.assign(
    shell.files.find((file) => file.path === '/release.json'),
    { sha256: pinned.sha256, size_bytes: pinned.size_bytes }
  );
  await write('shell-manifest.json', { ...shell, version: shellVersion(shell.files) });
  const delivery = JSON.parse(await readFile(resolve(output, 'delivery.json')));
  await write('delivery.json', {
    ...delivery,
    files: (await inventory(output)).filter((file) => file.path !== 'delivery.json'),
  });
}

test('a live deployment without transfer sizes is saved as the previous release, and is refused as a release to publish', async () => {
  const directory = await mkdtemp(resolve(tmpdir(), 'pages-release-'));
  let preview;
  try {
    const live = await writeReleaseFixtures(resolve(directory, 'live'));
    assert.equal(assemble(live).status, 0);
    await withoutTransferSizes(live.output);
    const refused = command('check.mjs', ['--dir', live.output]);
    assert.notEqual(refused.status, 0);
    assert.match(refused.stderr, /Runtime transfer sizes name the downloaded files/);
    preview = await startPreview({ dir: live.output });
    await assert.rejects(
      execFileAsync(process.execPath, [
        resolve(root, 'web/deploy/check.mjs'),
        '--url',
        preview.url,
      ]),
      /Runtime transfer sizes name the downloaded files/
    );
    const saved = resolve(directory, 'saved');
    await execFileAsync(process.execPath, [
      resolve(root, 'web/deploy/check.mjs'),
      '--url',
      preview.url,
      '--save',
      saved,
    ]);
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
    const checked = command('check.mjs', ['--dir', next.output]);
    assert.equal(checked.status, 0, checked.stderr);
  } finally {
    await preview?.close();
    await rm(directory, { recursive: true, force: true });
  }
});

test('assembly rejects an application that was not built for the browser', async () => {
  for (const applicationMode of ['http', null]) {
    const directory = await mkdtemp(resolve(tmpdir(), 'pages-release-'));
    try {
      const paths = await writeReleaseFixtures(directory, { applicationMode });
      const rejected = assemble(paths);
      assert.notEqual(rejected.status, 0, String(applicationMode));
      assert.match(rejected.stderr, /VITE_APPLICATION_MODE=browser/);
    } finally {
      await rm(directory, { recursive: true, force: true });
    }
  }
});

test('a Pages preview of the release serves notices and sources, and 404 for unknown paths', async () => {
  const directory = await mkdtemp(resolve(tmpdir(), 'pages-release-'));
  const paths = await writeReleaseFixtures(directory);
  let preview;
  try {
    const assembled = assemble(paths);
    assert.equal(assembled.status, 0, assembled.stderr);
    preview = await startPreview({ dir: paths.output });
    const get = (path) => fetch(new URL(path, preview.url), { redirect: 'manual' });
    const release = await (await get('/release.json')).json();
    const notices = await get(release.noticesUrl);
    assert.equal(await notices.text(), NOTICES);
    assert.match(notices.headers.get('content-type'), /^text\/plain/);
    const license = await get(release.noticesUrl.replace('NOTICES.md', 'LICENSES/fixture/COPYING'));
    assert.equal(await license.text(), LICENSE);
    assert.match(license.headers.get('content-type'), /^text\/plain/);
    assert.equal((await get('/sources.html')).headers.get('location'), '/sources');
    assert.match(
      await (await get('/sources')).text(),
      /<title>Vocal Analyzer source and licenses<\/title>/
    );
    for (const path of ['/api/v1/sessions', '/studio', '/runtime/unknown/NOTICES.md']) {
      const missing = await get(path);
      assert.equal(missing.status, 404, path);
      assert.match(await missing.text(), /Page not found/, path);
      assert.equal(missing.headers.get('cache-control'), 'no-store', path);
    }
    // check.mjs runs asynchronously: this process also serves the preview it requests.
    await execFileAsync(process.execPath, [
      resolve(root, 'web/deploy/check.mjs'),
      '--url',
      preview.url,
    ]);
  } finally {
    await preview?.close();
    await rm(directory, { recursive: true, force: true });
  }
});

test('a release publishes the speaker package under its manifest hash and names it in release.json', async () => {
  const directory = await mkdtemp(resolve(tmpdir(), 'pages-release-'));
  let preview;
  try {
    const paths = {
      ...(await writeReleaseFixtures(resolve(directory, 'first'))),
      speaker: resolve(directory, 'speaker'),
    };
    await writeSpeakerPackageFixture(paths.speaker);
    const manifestSha256 = await digest(resolve(paths.speaker, 'manifest.json'));
    const assembled = assemble(paths);
    assert.equal(assembled.status, 0, assembled.stderr);
    const release = JSON.parse(await readFile(resolve(paths.output, 'release.json')));
    // 13 bytes of model, an 8-byte WebAssembly module, an 11-byte runtime module and a 21-byte license.
    assert.deepEqual(release.speakerPackage, {
      packageId: 'wespeaker_voxceleb_resnet34@LM-7bb2f06e9df1-114537c08f23-ort1.24.3',
      manifestUrl: `/models/${manifestSha256}/manifest.json`,
      manifestSha256,
      downloadBytes: 53,
    });
    assert.equal(
      await readFile(resolve(paths.output, `models/${manifestSha256}/CC-BY-4.0.txt`), 'utf8'),
      'Fixture model license'
    );
    assert.ok(
      (await readFile(resolve(paths.output, 'sources.html'), 'utf8')).includes(
        `href="/models/${manifestSha256}/CC-BY-4.0.txt"`
      )
    );
    const checked = command('check.mjs', ['--dir', paths.output]);
    assert.equal(checked.status, 0, checked.stderr);
    preview = await startPreview({ dir: paths.output });
    const worker = await fetch(`${preview.url}/assets/speaker-worker/speaker.worker.js`);
    assert.equal(
      worker.headers.get('content-security-policy'),
      "default-src 'self'; script-src 'self' blob: 'wasm-unsafe-eval'; connect-src 'self'; object-src 'none'; base-uri 'self'"
    );
    assert.match(
      (await fetch(`${preview.url}${release.speakerPackage.manifestUrl}`)).headers.get(
        'cache-control'
      ),
      /immutable/
    );
    await execFileAsync(process.execPath, [
      resolve(root, 'web/deploy/check.mjs'),
      '--url',
      preview.url,
    ]);
    await preview.close();
    preview = undefined;

    // The next release replaces the package; tabs of this one still install it from there.
    const next = {
      ...(await writeReleaseFixtures(resolve(directory, 'next'))),
      speaker: resolve(directory, 'next-speaker'),
      previous: paths.output,
    };
    await writeSpeakerPackageFixture(next.speaker, { version: 'next' });
    assert.equal(assemble(next).status, 0);
    assert.equal(
      await digest(resolve(next.output, `models/${manifestSha256}/manifest.json`)),
      manifestSha256
    );
    assert.notEqual(
      JSON.parse(await readFile(resolve(next.output, 'release.json'))).speakerPackage
        .manifestSha256,
      manifestSha256
    );
    assert.equal(command('check.mjs', ['--dir', next.output]).status, 0);

    await writeFile(resolve(paths.speaker, 'ort-wasm-simd-threaded.mjs'), 'tampered');
    const tampered = assemble({ ...paths, output: resolve(directory, 'tampered') });
    assert.notEqual(tampered.status, 0);
    assert.match(tampered.stderr, /Artifact integrity mismatch: ort-wasm-simd-threaded.mjs/);
    await writeSpeakerPackageFixture(paths.speaker);
    await writeFile(resolve(paths.speaker, 'extra.bin'), 'unlisted');
    const unlisted = assemble({ ...paths, output: resolve(directory, 'unlisted') });
    assert.notEqual(unlisted.status, 0);
    assert.match(unlisted.stderr, /Unverified model package file: extra.bin/);
  } finally {
    await preview?.close();
    await rm(directory, { recursive: true, force: true });
  }
});

test('assembly rejects an application without a speaker worker', async () => {
  const directory = await mkdtemp(resolve(tmpdir(), 'pages-release-'));
  try {
    const paths = await writeReleaseFixtures(directory);
    await rm(resolve(paths.app, 'assets/speaker-worker'), { recursive: true });
    const rejected = assemble(paths);
    assert.notEqual(rejected.status, 0);
    assert.match(rejected.stderr, /App build has no speaker worker in assets\/speaker-worker\//);
  } finally {
    await rm(directory, { recursive: true, force: true });
  }
});
