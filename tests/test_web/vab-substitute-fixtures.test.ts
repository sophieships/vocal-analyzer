// The two committed browser backups (ADR 0003 point 5, decision 18) import into a fresh
// profile. They are substitutes exported from Playwright profiles that analyzed the public
// cmu-slt-a0001.wav fixture: version 1 from the September preview, version 2 from main.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { setup, restoredRecordings } from './browser-store-fixture';

const fixture = (name: string) =>
  new Blob([readFileSync(new URL(`../fixtures/storage/vab/${name}`, import.meta.url))]);

test('a version 1 backup restores its session, recording and practice record', async () => {
  const target = await setup();
  assert.deepEqual(
    await restoredRecordings(
      target.store,
      fixture('browser-backup-substitute-v1-preview-20260923.vab')
    ),
    { added: 1, skipped: 0 }
  );
  assert.equal((await target.store.listSessionIds()).length, 1);
  assert.equal((await target.store.listPracticeRecords()).length, 1);
  assert.equal(target.blobs.files.size, 1);
  target.store.close();
});

test('a version 2 backup restores its session, its unsaved recording and practice record', async () => {
  const target = await setup();
  assert.deepEqual(
    await restoredRecordings(
      target.store,
      fixture('browser-backup-substitute-v2-main-3218a0d9.vab')
    ),
    { added: 2, skipped: 0 }
  );
  assert.equal((await target.store.listSessionIds()).length, 1);
  assert.equal((await target.store.listJobs()).length, 1);
  assert.equal((await target.store.listPracticeRecords()).length, 1);
  assert.equal(target.blobs.files.size, 2);
  target.store.close();
});

test('a version 3 backup, with its report in the manifest, restores its session and recording', async () => {
  const target = await setup();
  assert.deepEqual(
    await restoredRecordings(
      target.store,
      fixture('browser-backup-substitute-v3-main-0a7b0280.vab')
    ),
    { added: 1, skipped: 0 }
  );
  assert.equal((await target.store.getSession('browser1')).result?.analysis.pitch?.median, 200);
  assert.equal(await (await target.store.sessionAudio('browser1')).text(), 'recording');
  target.store.close();
});
