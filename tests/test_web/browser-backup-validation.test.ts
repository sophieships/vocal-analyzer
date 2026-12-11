import assert from 'node:assert/strict';
import test from 'node:test';
import {
  jobProvenance,
  provenance,
  report,
  rewriteArchive,
  saved,
  setup,
} from './browser-store-fixture';
import { ARCHIVE_LIMITS } from '../../web/app/storage/archive-format';
import { ApplicationError } from '../../web/app/application/contracts';
import { restoreArchive } from '../../web/app/storage/restore';

test('corrupt, truncated, unsupported, and oversized manifests leave no visible imported data', async () => {
  const source = await setup();
  await saved(source.store);
  const archive = await source.store.exportArchive();
  const bytes = new Uint8Array(await archive.arrayBuffer());
  bytes[bytes.length - 1] ^= 1;
  const target = await setup();
  for (const invalid of [
    new Blob([bytes]),
    archive.slice(0, archive.size - 1),
    new Blob(['unsupported-format']),
  ]) {
    await assert.rejects(restoreArchive(target.store, invalid), { code: 'ARCHIVE_INVALID' });
  }
  const header = new Uint8Array(await archive.slice(0, 12).arrayBuffer());
  new DataView(header.buffer).setUint32(8, ARCHIVE_LIMITS.manifestBytes + 1, false);
  await assert.rejects(restoreArchive(target.store, new Blob([header])), {
    code: 'ARCHIVE_INVALID',
  });
  assert.deepEqual(await target.store.listSessionSummaries(), []);
  assert.equal((await target.store.getPreferences()).revision, 0);
  assert.equal(target.blobs.files.size, 0);
  source.store.close();
  target.store.close();
});

test('import quota exhaustion cleans staged audio and preserves destination preferences', async () => {
  const source = await setup();
  await saved(source.store);
  const target = await setup();
  await target.store.patchPreferences({ display: { resonance_unit: 'dispersion_hz' } }, 0);
  target.blobs.quota = 0;
  await assert.rejects(restoreArchive(target.store, await source.store.exportArchive()), {
    code: 'STORAGE_QUOTA',
  });
  assert.deepEqual(await target.store.listSessionSummaries(), []);
  assert.equal((await target.store.getPreferences()).revision, 1);
  source.store.close();
  target.store.close();
});

test('unsupported manifest versions and invalid practice metadata fail before staging', async () => {
  const source = await setup();
  await saved(source.store);
  const archive = await source.store.exportArchive();
  const target = await setup();
  const changes: Parameters<typeof rewriteArchive>[1][] = [
    (manifest) => {
      manifest.version = 999;
    },
    (manifest) => {
      manifest.preferences.target_overrides = { f0: { low: 300, high: 100 } };
    },
    (manifest) => {
      manifest.preferences.layout = { practice: [{ id: 'bad', type: 'unknown' }] };
    },
    (manifest) => {
      manifest.preferences.display = { resonance_unit: 'invalid' };
    },
    (manifest) => {
      manifest.settings.push({ key: 'practice-record:invalid', value: { id: 'other' } });
    },
    (manifest) => {
      manifest.sessions[0].audioId = 'missing';
    },
    (manifest) => {
      manifest.sessions[0].session.result = report;
    },
    (manifest) => {
      manifest.sessions[0].resultId = manifest.sessions[0].audioId;
    },
    (manifest) => {
      manifest.jobs = [
        {
          job: { id: 'job', status: 'error' },
          audioId: 'missing',
          audioType: 'audio/wav',
          provenance: jobProvenance,
          sessionId: 'job',
        },
      ];
    },
    (manifest) => {
      manifest.jobs = [
        {
          job: { id: 'job', status: 'done' },
          audioId: manifest.artifacts[0].id,
          audioType: 'audio/wav',
          provenance: jobProvenance,
          sessionId: 'job',
        },
      ];
    },
    (manifest) => {
      manifest.jobs = [
        {
          job: { id: 'one', status: 'error' },
          audioId: manifest.artifacts[0].id,
          audioType: 'audio/wav',
          provenance: jobProvenance,
          sessionId: 'one',
        },
      ];
    },
    (manifest) => {
      manifest.jobs = [
        {
          job: { id: 'job', status: 'error' },
          audioId: manifest.artifacts[0].id,
          audioType: 'audio/wav',
          provenance: jobProvenance,
          sessionId: 'other',
        },
      ];
    },
    (manifest) => {
      manifest.jobs = [
        {
          job: { id: 'job', status: 'error' },
          audioId: manifest.artifacts[0].id,
          audioType: 'audio/wav',
          provenance,
          sessionId: 'job',
        },
      ];
    },
  ];
  for (const change of changes) {
    await assert.rejects(
      restoreArchive(target.store, await rewriteArchive(archive, change)),
      ApplicationError
    );
    assert.equal(target.blobs.files.size, 0);
    assert.deepEqual(await target.store.listSessionSummaries(), []);
  }
  source.store.close();
  target.store.close();
});
