// Restoring a backup in the browser version and undoing it (web/app/storage/restore.ts).
import assert from 'node:assert/strict';
import test from 'node:test';
import { jobProvenance, rewriteArchive, saved, session, setup } from './browser-store-fixture';
import { practiceRecord } from './practice-record-fixture';
import { makeEditedTranscript } from './transcript-fixture';
import { editToAnalyze } from '../../web/app/application/browser-transcript';
import { openBrowserStore } from '../../web/app/storage/store';
import { restoreArchive, undoRestore } from '../../web/app/storage/restore';
import { request, transaction } from '../../web/app/storage/database';
import { validate } from '../../web/app/application/contracts';
import catalogs from '../../web/app/application/catalog.json';

const none = { sessions: 0, unfinished_analyses: 0, practice_records: 0, speaker_references: 0 };
const practice = (id: string) => validate('PracticeRecord', practiceRecord(id));
const pitchBand = async (store: Awaited<ReturnType<typeof setup>>['store']) =>
  (await store.getPreferences()).value.target_overrides?.pitch;

test('a restore replaces the bands the backup carries, and its undo puts the local ones back', async () => {
  const source = await setup();
  await source.store.patchPreferences({ target_overrides: { pitch: { low: 160, high: 220 } } }, 0);
  const backup = await source.store.exportArchive();
  const target = await setup();
  await target.store.patchPreferences({ target_overrides: { pitch: { low: 170, high: 230 } } }, 0);

  const planned = {
    dry_run: true,
    backup_version: 4,
    added: none,
    skipped: none,
    replaced: ['preferences.target_overrides'],
  };
  assert.deepEqual(await restoreArchive(target.store, backup, { dryRun: true }), planned);
  assert.deepEqual(await pitchBand(target.store), { low: 170, high: 230 });
  assert.deepEqual(await restoreArchive(target.store, backup), { ...planned, dry_run: false });
  assert.deepEqual(await pitchBand(target.store), { low: 160, high: 220 });

  assert.deepEqual(await undoRestore(target.store), {
    removed: { recordings: 0, practice_records: 0, speaker_references: 0 },
    kept: [],
  });
  assert.deepEqual(await pitchBand(target.store), { low: 170, high: 230 });
  await assert.rejects(undoRestore(target.store), {
    code: 'RESTORE_UNDO_UNAVAILABLE',
    status: 404,
  });
  source.store.close();
  target.store.close();
});

test('a setting changed after the restore survives its undo and is named in kept', async () => {
  const source = await setup();
  await source.store.putSetting('app-config', {
    ...catalogs.config,
    goal_profile: 'feminine_reference',
    goal_profile_chosen: true,
    goal_profile_origin: null,
    show_classification: false,
    analysis_settings: {
      ...catalogs.config.analysis_settings,
      goal_profile: 'feminine_reference',
      pitch_floor: 90,
      pitch_ceiling: 450,
    },
  });
  await source.store.patchPreferences({ display: { resonance_unit: 'vtl_cm' } }, 0);
  const target = await setup();

  const restored = await restoreArchive(target.store, await source.store.exportArchive());
  assert.deepEqual(restored.replaced, [
    'preferences.display',
    'settings.goal_profile',
    'settings.show_classification',
    'settings.pitch_range',
  ]);
  type Config = typeof catalogs.config;
  const config = (await target.store.getSetting<Config>('app-config'))!;
  assert.deepEqual(
    [
      config.goal_profile,
      config.goal_profile_chosen,
      config.show_classification,
      config.analysis_settings.pitch_floor,
      config.analysis_settings.pitch_ceiling,
    ],
    ['feminine_reference', true, false, 90, 450]
  );
  // The person narrows the pitch range and picks hertz again after the restore.
  await target.store.putSetting('app-config', {
    ...config,
    analysis_settings: { ...config.analysis_settings, pitch_floor: 100, pitch_ceiling: 400 },
  });
  await target.store.patchPreferences(
    { display: { resonance_unit: 'dispersion_hz' } },
    (await target.store.getPreferences()).revision
  );

  assert.deepEqual((await undoRestore(target.store)).kept, [
    'preferences.display',
    'settings.pitch_range',
  ]);
  const undone = (await target.store.getSetting<Config>('app-config'))!;
  assert.deepEqual(
    [
      undone.goal_profile,
      undone.goal_profile_chosen,
      undone.show_classification,
      undone.analysis_settings.pitch_floor,
      undone.analysis_settings.pitch_ceiling,
    ],
    ['custom_tracking_only', false, true, 100, 400]
  );
  assert.equal(
    (await target.store.getPreferences()).value.display?.resonance_unit,
    'dispersion_hz'
  );
  source.store.close();
  target.store.close();
});

for (const [origin, expectedRecord] of [
  ['imported', 'practice'],
  ['matching', 'local'],
  ['second replacement', 'local'],
  ['collision', undefined],
  ['different audio', undefined],
  ['missing audio', undefined],
  ['different retry', undefined],
  ['deleted', undefined],
  ['absent', undefined],
  ['changed during analysis', undefined],
] as const) {
  test(`a restored retry keeps its audio and replaces only a verified source (${origin})`, async () => {
    const source = await setup();
    const target = await setup();
    const pin = { reference_recordings: { masculine_reference: 'original' } };
    if (origin !== 'absent') {
      await saved(source.store, 'original', { input: { record_id: 'practice' } });
      await source.store.putEditedTranscript('original', makeEditedTranscript());
      await source.store.patchPreferences(pin, 0);
    }
    if (origin !== 'imported' && origin !== 'absent') {
      await saved(target.store, 'original', { input: { record_id: 'local' } });
      await target.store.putEditedTranscript('original', makeEditedTranscript());
      const audioId = (await target.store.getSessionRecord('original')).audioId!;
      if (expectedRecord === 'local') {
        await saved(source.store, 'other');
        await target.store.createPracticeRecord(practice('local'));
        await target.store.patchPreferences(
          { reference_recordings: { feminine_reference: 'original' } },
          0
        );
      }
      if (origin === 'different audio') await target.blobs.put(audioId, new Blob(['other']));
      if (origin === 'missing audio') await target.blobs.remove(audioId);
      if (origin === 'deleted') await target.store.deleteSession('original');
    }
    const bytes = origin === 'different retry' ? 'other' : 'recording';
    await source.store.createJob(
      {
        id: 'retry',
        status: 'queued',
        input: { transcript_source: 'edited', record_id: 'unverified' },
      },
      new Blob([bytes], { type: 'audio/wav' }),
      { ...jobProvenance, rerun_of: 'original', input_sha256: 'a'.repeat(64) }
    );
    let backup = await source.store.exportArchive();
    if (origin === 'collision')
      backup = await rewriteArchive(backup, (manifest) => {
        manifest.sessions[0].session.timestamp = '2020-01-01T12:00:00Z';
      });
    await restoreArchive(target.store, backup, { duplicates: 'skip' });
    target.store.close();
    const store = await openBrowserStore(target.options);
    await store.submitHeldJob('retry');
    const claim = await store.claimJob('retry', 'tab');
    assert.ok(claim);
    const edit = await editToAnalyze(store, claim.job, claim.provenance.rerun_of);
    const changed = origin === 'changed during analysis';
    assert.deepEqual(
      edit?.words.map((word) => word.text),
      expectedRecord || changed ? ['hello', 'there'] : undefined
    );
    if (changed) {
      const audioId = await store.stageBlob(new Blob(['other']));
      await transaction(store.database, ['sessions', 'staging'], 'readwrite', async (tx) => {
        const sessions = tx.objectStore('sessions');
        const row = await request(sessions.get('original'));
        await store.publishStaged(tx, [audioId]);
        await request(sessions.put({ ...row!, audioId }, 'original'));
      });
    }
    await store.completeJob('retry', claim.generation, 'tab', session('retry'));
    await claim.release();
    const retry = await store.getSessionRecord('retry');
    assert.equal(await (await target.blobs.get(retry.audioId!)).text(), bytes);
    assert.equal(retry.recordId, expectedRecord);
    assert.equal(!!retry.editedTranscript, !!expectedRecord);
    const reference = (await store.getPreferences()).value.reference_recordings
      ?.masculine_reference;
    assert.equal(
      reference,
      expectedRecord ? 'retry' : changed || origin === 'different retry' ? 'original' : undefined
    );
    if (!expectedRecord && origin !== 'deleted' && origin !== 'absent') {
      const original = await store.getSessionRecord('original');
      assert.equal(original.recordId, 'local');
      assert.ok(original.editedTranscript);
      if (origin !== 'missing audio')
        assert.equal(
          await (await target.blobs.get(original.audioId!)).text(),
          changed || origin === 'different audio' ? 'other' : 'recording'
        );
    } else await assert.rejects(store.getSession('original'), { code: 'NOT_FOUND' });
    if (expectedRecord) {
      let winner = 'retry';
      if (origin === 'second replacement') {
        winner = 'next';
        await store.createJob({ id: winner, status: 'queued' }, new Blob(['recording']), {
          ...jobProvenance,
          rerun_of: 'retry',
        });
        const next = await store.claimJob(winner, 'tab');
        assert.ok(next);
        await store.completeJob(winner, next.generation, 'tab', session(winner));
        await next.release();
        await assert.rejects(store.getSession('retry'), { code: 'NOT_FOUND' });
      }
      assert.equal((await undoRestore(store)).removed.recordings, 1);
      store.close();
      const reopened = await openBrowserStore(target.options);
      if (origin === 'imported') {
        await assert.rejects(reopened.getSession('retry'), { code: 'NOT_FOUND' });
      } else {
        await assert.rejects(reopened.getSession('other'), { code: 'NOT_FOUND' });
        const kept = await reopened.getSessionRecord(winner);
        assert.equal(await (await target.blobs.get(kept.audioId!)).text(), 'recording');
        assert.deepEqual(
          kept.editedTranscript?.words.map((word) => word.text),
          ['hello', 'there']
        );
        assert.equal(kept.recordId, 'local');
        assert.deepEqual((await reopened.getPreferences()).value.reference_recordings, {
          feminine_reference: winner,
        });
      }
      reopened.close();
    } else store.close();
    source.store.close();
  });
}

test('a corrupt archive changes nothing, and the last restore can still be undone', async () => {
  const source = await setup();
  await saved(source.store);
  await source.store.patchPreferences({ target_overrides: { pitch: { low: 160, high: 220 } } }, 0);
  const backup = await source.store.exportArchive();
  const bytes = new Uint8Array(await backup.arrayBuffer());
  bytes[bytes.length - 1] ^= 1;
  const target = await setup();
  await target.store.patchPreferences({ target_overrides: { pitch: { low: 170, high: 230 } } }, 0);

  for (const dryRun of [true, false])
    await assert.rejects(restoreArchive(target.store, new Blob([bytes]), { dryRun }), {
      code: 'ARCHIVE_INVALID',
    });
  assert.deepEqual(await pitchBand(target.store), { low: 170, high: 230 });
  assert.equal((await target.store.getPreferences()).revision, 1);
  assert.deepEqual(await target.store.listSessionSummaries(), []);
  assert.equal(target.blobs.files.size, 0);
  await assert.rejects(undoRestore(target.store), { code: 'RESTORE_UNDO_UNAVAILABLE' });

  await restoreArchive(target.store, backup);
  await assert.rejects(restoreArchive(target.store, new Blob([bytes])), {
    code: 'ARCHIVE_INVALID',
  });
  assert.deepEqual((await undoRestore(target.store)).removed, {
    recordings: 1,
    practice_records: 0,
    speaker_references: 0,
  });
  assert.deepEqual(await pitchBand(target.store), { low: 170, high: 230 });
  source.store.close();
  target.store.close();
});

test('undo removes every added item and leaves no tombstone, so the backup restores again', async () => {
  const source = await setup();
  await saved(source.store);
  await source.store.createJob(
    { id: 'failed', status: 'queued' },
    new Blob(['failed audio'], { type: 'audio/wav' }),
    jobProvenance
  );
  await source.store.cancelJob('failed');
  await source.store.createPracticeRecord(practice('drill'));
  await source.store.putSetting('speaker-references', [
    { name: 'me', created_at: '2026-09-22T00:00:00Z', speaker: { embedding: [1] } },
  ]);
  await source.store.putSetting('speaker-embeddings', [
    { session_id: 'one', speaker: { embedding: [2] } },
  ]);
  const backup = await source.store.exportArchive();
  const target = await setup();
  await target.store.putSetting('speaker-references', [
    { name: 'here', created_at: '2026-09-01T00:00:00Z', speaker: { embedding: [3] } },
  ]);

  const added = { sessions: 1, unfinished_analyses: 1, practice_records: 1, speaker_references: 1 };
  assert.deepEqual((await restoreArchive(target.store, backup)).added, added);
  assert.deepEqual(await target.store.getSetting('speaker-embeddings'), [
    { session_id: 'one', speaker: { embedding: [2] } },
  ]);
  assert.deepEqual(await undoRestore(target.store), {
    removed: { recordings: 2, practice_records: 1, speaker_references: 1 },
    kept: [],
  });
  assert.deepEqual(await target.store.listSessionSummaries(), []);
  assert.deepEqual(await target.store.listJobs(), []);
  assert.deepEqual(await target.store.listPracticeRecords(), []);
  assert.deepEqual(await target.store.getSetting('speaker-references'), [
    { name: 'here', created_at: '2026-09-01T00:00:00Z', speaker: { embedding: [3] } },
  ]);
  assert.deepEqual(await target.store.getSetting('speaker-embeddings'), []);
  assert.equal(target.blobs.files.size, 0);

  assert.deepEqual((await restoreArchive(target.store, backup)).added, added);
  assert.equal(await (await target.store.sessionAudio('one')).text(), 'recording');
  source.store.close();
  target.store.close();
});

test('a recording deleted after the restore stays deleted, and the undo counts only what it removed', async () => {
  const source = await setup();
  for (const id of ['one', 'two']) await saved(source.store, id);
  const target = await setup();
  await restoreArchive(target.store, await source.store.exportArchive());
  await target.store.deleteSession('one');
  assert.deepEqual((await undoRestore(target.store)).removed, {
    recordings: 1,
    practice_records: 0,
    speaker_references: 0,
  });
  await assert.rejects(restoreArchive(target.store, await source.store.exportArchive()), {
    code: 'SESSION_DELETED',
  });
  source.store.close();
  target.store.close();
});

test('undo refuses a journal of another version and changes nothing', async () => {
  const source = await setup();
  await source.store.patchPreferences({ target_overrides: { pitch: { low: 160, high: 220 } } }, 0);
  const target = await setup();
  await restoreArchive(target.store, await source.store.exportArchive());
  await transaction(
    target.store.database,
    ['preferences'],
    'readwrite',
    async (tx: IDBTransaction) => {
      const journal = await request(tx.objectStore('preferences').get('last-restore'));
      await request(tx.objectStore('preferences').put({ ...journal, version: 2 }, 'last-restore'));
    }
  );
  await assert.rejects(undoRestore(target.store), {
    code: 'RESTORE_UNDO_UNAVAILABLE',
    status: 409,
  });
  assert.deepEqual(await pitchBand(target.store), { low: 160, high: 220 });
  source.store.close();
  target.store.close();
});

test("undo reads a journal written in version 1's shape", async () => {
  const source = await setup();
  await saved(source.store);
  await source.store.patchPreferences({ target_overrides: { pitch: { low: 160, high: 220 } } }, 0);
  const target = await setup();
  await target.store.patchPreferences({ target_overrides: { pitch: { low: 170, high: 230 } } }, 0);
  await restoreArchive(target.store, await source.store.exportArchive());
  // Version 1, written out by hand: a change to the journal's fields fails this test until it
  // gets a version of its own. applied_at is the store clock's time of the restore.
  const journal = {
    version: 1,
    created_at: '2026-11-01T12:00:00.000Z',
    applied_at: new Date(1000).toISOString(),
    sessions: ['one'],
    jobs: [],
    practice_records: [],
    references: [],
    replaced: ['preferences.target_overrides'],
    preferences: {
      before: { schema_version: 2, target_overrides: { pitch: { low: 170, high: 230 } } },
      after: { schema_version: 2, target_overrides: { pitch: { low: 160, high: 220 } } },
    },
    config: { stored: false, before: catalogs.config, after: catalogs.config },
  };
  await transaction(target.store.database, ['preferences'], 'readwrite', async (tx) => {
    await request(tx.objectStore('preferences').put(journal, 'last-restore'));
  });
  assert.deepEqual(await undoRestore(target.store), {
    removed: { recordings: 1, practice_records: 0, speaker_references: 0 },
    kept: [],
  });
  assert.deepEqual(await pitchBand(target.store), { low: 170, high: 230 });
  assert.deepEqual(await target.store.listSessionSummaries(), []);
  source.store.close();
  target.store.close();
});

/** A device with a backup of one saved session and one practice record restored on it. */
async function restoredDevice() {
  const source = await setup();
  await saved(source.store);
  await source.store.createPracticeRecord(practice('drill'));
  const target = await setup();
  await restoreArchive(target.store, await source.store.exportArchive());
  source.store.close();
  return target;
}
const listed = async (store: Awaited<ReturnType<typeof setup>>['store']) => [
  ...(await store.listSessionSummaries()).map((row) => row.summary.id),
  ...(await store.listPracticeRecords()).map((row) => row.id),
];
const journalRow = (store: Awaited<ReturnType<typeof setup>>['store']) =>
  transaction(store.database, ['preferences'], 'readonly', (tx) =>
    request(tx.objectStore('preferences').get('last-restore'))
  );
const expired = {
  code: 'RESTORE_UNDO_UNAVAILABLE',
  status: 409,
  message: 'This restore is kept and can no longer be undone.',
};

test('undo 30 s after the restore removes what it added', async () => {
  const target = await restoredDevice();
  target.advance(30_000);
  assert.deepEqual((await undoRestore(target.store)).removed, {
    recordings: 1,
    practice_records: 1,
    speaker_references: 0,
  });
  assert.deepEqual(await listed(target.store), []);
  target.store.close();
});

test('undo 61 s after the restore is refused, keeps the restore and removes the journal', async () => {
  const target = await restoredDevice();
  target.advance(61_000);
  await assert.rejects(undoRestore(target.store), expired);
  assert.deepEqual(await listed(target.store), ['one', 'drill']);
  assert.equal(await journalRow(target.store), undefined);
  target.store.close();
});

test('undo of a journal written without applied_at is refused', async () => {
  const target = await restoredDevice();
  await transaction(
    target.store.database,
    ['preferences'],
    'readwrite',
    async (tx: IDBTransaction) => {
      const prefs = tx.objectStore('preferences');
      const { applied_at: _, ...journal } = await request(prefs.get('last-restore'));
      await request(prefs.put(journal, 'last-restore'));
    }
  );
  await assert.rejects(undoRestore(target.store), expired);
  assert.deepEqual(await listed(target.store), ['one', 'drill']);
  assert.equal(await journalRow(target.store), undefined);
  target.store.close();
});
