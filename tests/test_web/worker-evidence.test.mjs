import assert from 'node:assert/strict';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { resolve } from 'node:path';
import test from 'node:test';
import { checkWorkerEvidence, workerIdentity } from '../../web/deploy/worker-evidence.mjs';

test('promotion needs two successful browser runs for this exact package', async (t) => {
  const dir = await mkdtemp(resolve(tmpdir(), 'worker-evidence-'));
  t.after(() => rm(dir, { recursive: true }));
  const commit = '1'.repeat(40);
  const release = { applicationSourceRevision: commit, releaseId: 'a'.repeat(64) };
  const delivery = {
    files: [
      { path: 'assets/vocal_core_wasm-abc.wasm', sha256: 'b'.repeat(64) },
      { path: 'sw.js', sha256: 'c'.repeat(64) },
    ],
  };
  const identity = await workerIdentity(release, delivery);
  const record = (engine, passed) =>
    writeFile(
      resolve(dir, engine + '.json'),
      JSON.stringify({ engine, version: '1.2', identity, passed })
    );
  const check = () => checkWorkerEvidence(dir, commit, release, delivery);
  await record('chromium', true);
  await assert.rejects(check, { code: 'ENOENT' });
  await record('webkit', false);
  await assert.rejects(check, /webkit/);
  await record('webkit', true);
  await check();
  await assert.rejects(checkWorkerEvidence(dir, '2'.repeat(40), release, delivery));
  delivery.files[1].sha256 = 'd'.repeat(64);
  await assert.rejects(check, /evidence mismatch/);
});
