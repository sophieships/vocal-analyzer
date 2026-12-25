// Restoring a backup in the browser version and undoing it (web/app/storage/restore.ts).
import assert from 'node:assert/strict';
import test from 'node:test';
import {
  jobProvenance,
  pitchBand,
  rewriteArchive,
  saved,
  session,
  setup,
} from './browser-store-fixture';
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

test('a restore replaces the bands the backup carries, and its undo puts the local ones back', async () => {
  const source = await setup();
  await source.store.patchPreferences({ target_overrides: { pitch: { low: 160, high: 220 } } }, 0);
  const backup = await source.store.exportArchive();
  const target = await setup();
  await target.store.patchPreferences({ target_overrides: { pitch: { low: 170, high: 230 } } }, 0);

  const planned = {
    dry_run: true,
    restore_id: null,
    backup_version: 4,
    added: none,
    skipped: none,
    replaced: ['preferences.target_overrides'],
  };
  assert.deepEqual(await restoreArchive(target.store, backup, { dryRun: true }), planned);
  assert.deepEqual(await pitchBand(target.store), { low: 170, high: 230 });
  const restored = await restoreArchive(target.store, backup);
  assert.deepEqual({ ...restored, restore_id: null }, { ...planned, dry_run: false });
  assert.deepEqual(await pitchBand(target.store), { low: 160, high: 220 });

  assert.deepEqual(await undoRestore(target.store, restored.restore_id!), {
    removed: { recordings: 0, practice_records: 0, speaker_references: 0 },
    kept: [],
  });
  assert.deepEqual(await pitchBand(target.store), { low: 170, high: 230 });
  await assert.rejects(undoRestore(target.store, restored.restore_id!), {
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

  assert.deepEqual((await undoRestore(target.store, restored.restore_id!)).kept, [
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
    const restored = await restoreArchive(target.store, backup, { duplicates: 'skip' });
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
      assert.equal((await undoRestore(store, restored.restore_id!)).removed.recordings, 1);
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
  await assert.rejects(undoRestore(target.store, 'none'), { code: 'RESTORE_UNDO_UNAVAILABLE' });

  const restored = await restoreArchive(target.store, backup);
  await assert.rejects(restoreArchive(target.store, new Blob([bytes])), {
    code: 'ARCHIVE_INVALID',
  });
  assert.deepEqual((await undoRestore(target.store, restored.restore_id!)).removed, {
    recordings: 1,
    practice_records: 0,
    speaker_references: 0,
  });
  assert.deepEqual(await pitchBand(target.store), { low: 170, high: 230 });
  source.store.close();
  target.store.close();
});

test('a restore skips a practice record it cannot read and restores the rest', async (t) => {
  const source = await setup();
  await saved(source.store);
  await source.store.createPracticeRecord(practice('good'));
  const bad = { ...practiceRecord('bad'), duration_seconds: 'long' };
  await source.store.putSetting('practice-record:bad', bad);
  const one = await source.store.exportArchive();
  await source.store.putSetting('practice-record:empty', null);
  const two = await source.store.exportArchive();
  t.mock.method(console, 'warn', () => {});

  for (const [backup, unreadable] of [
    [one, 1],
    [two, 2],
  ] as const) {
    const target = await setup();
    for (const dryRun of [true, false]) {
      const restored = await restoreArchive(target.store, backup, { dryRun });
      assert.deepEqual(restored.added, { ...none, sessions: 1, practice_records: 1 });
      assert.deepEqual(restored.skipped, { ...none, practice_records: unreadable });
    }
    assert.equal((await target.store.listSessionSummaries()).length, 1);
    assert.deepEqual(
      (await target.store.listPracticeRecords()).map((row) => row.id),
      ['good']
    );
    assert.equal(await target.store.getSetting('practice-record:bad'), undefined);
    target.store.close();
  }
  source.store.close();
});

test('a damaged local session neither stops a restore nor counts as a verified copy', async (t) => {
  const source = await setup();
  await saved(source.store);
  await saved(source.store, 'two');
  await source.store.patchPreferences({ reference_recordings: { feminine_reference: 'one' } }, 0);
  const backup = await source.store.exportArchive();
  const target = await setup();
  await saved(target.store);
  await transaction(target.store.database, ['sessions'], 'readwrite', async (tx) => {
    const row = await request(tx.objectStore('sessions').get('one'));
    await request(
      tx.objectStore('sessions').put({ audioId: row?.audioId, audioType: 'audio/wav' }, 'one')
    );
  });
  const warn = t.mock.method(console, 'warn', () => {});

  const restored = await restoreArchive(target.store, backup, { duplicates: 'skip' });
  assert.deepEqual(restored.added, { ...none, sessions: 1 });
  assert.deepEqual(restored.skipped, { ...none, sessions: 1 });
  assert.equal((await target.store.getSession('two')).id, 'two');
  assert.deepEqual((await target.store.getPreferences()).value.reference_recordings ?? {}, {});
  assert.deepEqual(
    warn.mock.calls.map((call) => call.arguments),
    [["The saved recording one is damaged, so the backup's copy was not restored over it."]]
  );
  source.store.close();
  target.store.close();
});
