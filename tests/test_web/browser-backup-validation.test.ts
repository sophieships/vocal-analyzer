import assert from 'node:assert/strict';
import test from 'node:test';
import { IDBFactory } from 'fake-indexeddb';
import {
  MemoryBlobs,
  jobProvenance,
  provenance,
  report,
  restoredRecordings,
  rewriteArchive,
  saved,
  session,
  setup,
} from './browser-store-fixture';
import { practiceRecord } from './practice-record-fixture';
import { makeEditedTranscript } from './transcript-fixture';
import { recordingFile } from '../../web/app/application/wav';
import { ARCHIVE_LIMITS } from '../../web/app/storage/archive-format';
import { ApplicationError } from '../../web/app/application/contracts';
import { request, transaction } from '../../web/app/storage/database';
import { restoreArchive } from '../../web/app/storage/restore';
import { openBrowserStore } from '../../web/app/storage/store';

test('full and selected backups recover a v6 job report without replacing the edited session', async (t) => {
  const indexedDB = new IDBFactory();
  const opening = indexedDB.open('vocal-analyzer', 6);
  opening.onupgradeneeded = () => {
    const sessions = opening.result.createObjectStore('sessions');
    sessions.createIndex('record_id', 'recordId');
    const jobs = opening.result.createObjectStore('jobs');
    jobs.createIndex('record_id', 'job.input.record_id');
    const audio = { audioId: 'wav', audioType: 'audio/wav' };
    sessions.add(
      {
        ...audio,
        session: { ...session('take'), result: null, label: 'Edited take' },
        models: [],
        recordId: 'practice',
        editedTranscript: makeEditedTranscript(),
      },
      'take'
    );
    jobs.add(
      {
        ...audio,
        job: { id: 'old', status: 'done', result: report },
        sessionId: 'take',
        provenance,
      },
      'old'
    );
  };
  (await request(opening)).close();
  const blobs = new MemoryBlobs();
  const wav = recordingFile([new ArrayBuffer(32000)], 16000, 16000, 'voice.wav');
  await blobs.put('wav', wav);
  const store = await openBrowserStore({ indexedDB, blobs, channel: null });
  t.after(() => store.close());
  await saved(store, 'other');
  for (const ids of [undefined, ['take']]) {
    const target = await setup();
    t.after(() => target.store.close());
    assert.deepEqual(await restoredRecordings(target.store, await store.exportArchive(ids)), {
      added: ids ? 1 : 2,
      skipped: 0,
    });
    assert.deepEqual((await target.store.listSessionIds()).sort(), ids ?? ['other', 'take']);
    const row = await target.store.getSessionRecord('take');
    assert.equal(row.session.result?.analysis.pitch?.median, 200);
    assert.equal(row.session.timestamp, '2026-09-22T00:00:00Z');
    assert.equal(row.session.label, 'Edited take');
    assert.equal(row.recordId, 'practice');
    assert.equal(row.editedTranscript?.words[1].text, 'there');
    assert.deepEqual(row.provenance, provenance);
    assert.deepEqual(
      await (await target.store.sessionAudio('take')).arrayBuffer(),
      await wav.arrayBuffer()
    );
  }
});

test('a different audio file or a second donor makes report recovery ambiguous', async (t) => {
  const { store } = await setup();
  t.after(() => store.close());
  await saved(store, 'one');
  await saved(store, 'other');
  const donor = await store.getJobRecord('one');
  donor.job.result = report;
  await transaction(store.database, ['jobs', 'sessions'], 'readwrite', async (tx) => {
    const sessions = tx.objectStore('sessions');
    const row = await request(sessions.get('one'));
    assert.ok(row);
    row.session.result = null;
    await request(sessions.put(row, 'one'));
    await request(tx.objectStore('jobs').put({ ...donor, audioId: 'different' }, 'one'));
  });
  await assert.rejects(store.exportArchive(['one']), {
    code: 'RECORDING_UNREADABLE',
  });
  await transaction(store.database, ['jobs'], 'readwrite', async (tx) => {
    const jobs = tx.objectStore('jobs');
    await request(jobs.put(donor, 'one'));
    await request(jobs.add({ ...donor, job: { ...donor.job, id: 'duplicate' } }, 'duplicate'));
  });
  await assert.rejects(store.exportArchive(), { code: 'RECORDING_UNREADABLE' });
  const target = await setup();
  t.after(() => target.store.close());
  await restoreArchive(target.store, await store.exportArchive(['other']));
  assert.deepEqual(await target.store.listSessionIds(), ['other']);
});

test('export identifies a recording whose session and audio are both missing', async () => {
  const { store, blobs } = await setup();
  await saved(store);
  await transaction(store.database, ['sessions'], 'readwrite', (tx) =>
    request(tx.objectStore('sessions').put(null, 'one'))
  );
  blobs.files.clear();
  await assert.rejects(store.exportArchive(), {
    code: 'RECORDING_UNREADABLE',
    message: /voice\.wav/,
  });
  store.close();
});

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
      manifest.settings.push({ key: 'practice-record:invalid', value: practiceRecord('other') });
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
