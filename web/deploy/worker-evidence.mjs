// Evidence stays outside the immutable package. The inventory includes the release manifest,
// worker, WASM, service worker and all files carried over from earlier releases.
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { resolve } from 'node:path';
import { digest, readJson } from './release.mjs';

export const SPEECH_WAV_PATH = 'spikes/fixtures/cmu-slt-a0001.wav';

export async function workerIdentity(release, delivery) {
  const modules = delivery.files.filter((f) => /^assets\/vocal_core_wasm-.*\.wasm$/.test(f.path));
  assert.equal(modules.length, 1, 'Expected one bundled acoustic core');
  assert.match(release.releaseId, /^[0-9a-f]{64}$/);
  assert.match(modules[0].sha256, /^[0-9a-f]{64}$/);
  return {
    commit: release.applicationSourceRevision,
    application: release.releaseId,
    inventory: createHash('sha256').update(JSON.stringify(delivery)).digest('hex'),
    wasm: modules[0].sha256,
    fixture: await digest(resolve(import.meta.dirname, '../..', SPEECH_WAV_PATH)),
  };
}

export async function checkWorkerEvidence(directory, commit, release, delivery) {
  assert.match(commit, /^[0-9a-f]{40}$/);
  assert.equal(release.applicationSourceRevision, commit);
  const expected = await workerIdentity(release, delivery);
  for (const engine of ['chromium', 'webkit']) {
    const evidence = await readJson(resolve(directory, engine + '.json'));
    assert.equal(evidence.engine, engine);
    assert.match(evidence.version, /^\d+(\.\d+)+$/);
    assert.deepEqual(evidence.identity, expected, engine + ' saved-report evidence mismatch');
    assert.equal(evidence.passed, true, engine);
  }
}
