// Backup export and restore in the browser version (web/app/storage/interchange.ts, restore.ts and archive-format.ts).
import assert from 'node:assert/strict';
import test from 'node:test';
import { jobProvenance, provenance, report, rewriteArchive, saved, session, setup, restoredRecordings } from './browser-store-fixture';
import { ARCHIVE_LIMITS } from '../../web/app/storage/archive-format';
import { ApplicationError, validate, type AnalysisReport } from '../../web/app/application/contracts';
import { BrowserSpeakerHistory } from '../../web/app/inference/speaker-history';
import { restoreArchive } from '../../web/app/storage/restore';
import catalogs from '../../web/app/application/catalog.json';

const practice = (id: string) => validate('PracticeRecord', {
  id, timestamp: '2026-09-22T00:00:00Z', duration_seconds: 5,
  median_pitch_hz: 200, percent_in_target: null, target_low: null, target_high: null,
  feedback_mode: 'guide', self_rating: null, session_id: null, plan_id: null, exercise_id: null,
  stage_kind: null, exercise: null, exercise_adherence: null, median_dispersion_hz: null,
  dispersion_estimator: null,
});

test('archive transfer preserves recording/report/references/preferences/practice atomically', async () => {
  const source = await setup();
  await saved(source.store);
  await source.store.patchPreferences({ display: { resonance_unit: 'vtl_cm' } }, 0);
  await source.store.putSetting('speaker-references', [{ name: 'me', created_at: '2026-09-22T00:00:00Z', embedding: [0.1, 0.2], artifact_sha256: 'a'.repeat(64), preprocessing_id: 'features-v1' }]);
  await source.store.createPracticeRecord(practice('practice'));
  const archive = await source.store.exportArchive();
  const target = await setup();
  assert.deepEqual(await restoredRecordings(target.store, archive), { added: 1, skipped: 0 });
  assert.deepEqual(await target.store.getSession('one'), await source.store.getSession('one'));
  assert.equal(await (await target.store.sessionAudio('one')).text(), 'recording');
  assert.deepEqual(await target.store.getSetting('speaker-references'), await source.store.getSetting('speaker-references'));
  assert.deepEqual((await target.store.listPracticeRecords()).map(record => record.id), ['practice']);
  assert.deepEqual((await target.store.getPreferences()).value, (await source.store.getPreferences()).value);
  await assert.rejects(restoreArchive(target.store, archive), { code: 'ARCHIVE_DUPLICATE' });
  assert.deepEqual(await restoredRecordings(target.store, archive, { duplicates: 'skip' }), { added: 0, skipped: 1 });
  await target.store.recover();
  assert.equal(target.blobs.files.size, 1);
  source.store.close(); target.store.close();
});

test('a backup whose reports total more than 16 MiB exports and imports every session, report and practice record', async () => {
  const source = await setup();
  // 700,000 samples of "0.123456," make each report about 6.3 MB, so three pass 16 MiB.
  const samples = new Array<number>(700_000).fill(0.123456);
  const { timeline } = report;
  assert.ok(timeline);
  for (const id of ['a', 'b', 'c']) {
    await source.store.createJob({ id, status: 'queued' }, new Blob([`recording ${id}`], { type: 'audio/wav' }), provenance);
    const claim = await source.store.claimJob(id, 'tab-a');
    assert.ok(claim);
    const result: AnalysisReport = { ...report, timeline: { ...timeline, waveform_samples: samples } };
    assert.equal(await source.store.completeJob(id, claim.generation, 'tab-a', { ...session(id), result }), true);
  }
  await source.store.createPracticeRecord(practice('drill'));
  const archive = await source.store.exportArchive();
  assert.ok(archive.size > 16 * 1024 ** 2);
  const target = await setup();
  assert.deepEqual(await restoredRecordings(target.store, archive), { added: 3, skipped: 0 });
  assert.deepEqual((await target.store.listSessionIds()).sort(), ['a', 'b', 'c']);
  for (const id of ['a', 'b', 'c']) {
    const { result } = await target.store.getSession(id);
    assert.ok(result?.timeline);
    assert.equal(result.timeline.waveform_samples.length, 700_000);
    assert.equal(result.timeline.waveform_samples[699_999], 0.123456);
    assert.equal(result.analysis.pitch?.median, 200);
    assert.equal(await (await target.store.sessionAudio(id)).text(), `recording ${id}`);
  }
  assert.deepEqual((await target.store.listPracticeRecords()).map(record => record.id), ['drill']);
  // Only the three recordings are stored as files; the reports are in the session rows.
  await target.store.recover();
  assert.equal(target.blobs.files.size, 3);
  source.store.close(); target.store.close();
});

test('a full backup restores recordings that have no saved session: failed, cancelled, queued and held', async () => {
  const source = await setup();
  await saved(source.store);
  await source.store.createJob({ id: 'failed', status: 'queued', filename: 'failed.wav' }, new Blob(['failed audio'], { type: 'audio/wav' }), jobProvenance);
  const claim = await source.store.claimJob('failed', 'tab-a');
  assert.ok(claim);
  // The browser application records an error without details as `details: undefined`.
  await source.store.failJob('failed', claim.generation, 'tab-a', { code: 'DECODE', message: 'The file could not be decoded.', details: undefined });
  await source.store.createJob({ id: 'cancelled', status: 'queued' }, new Blob(['cancelled audio'], { type: 'audio/webm' }), jobProvenance);
  await source.store.cancelJob('cancelled');
  await source.store.createJob({ id: 'queued', status: 'queued' }, new Blob(['queued audio'], { type: 'audio/wav' }), jobProvenance);
  await source.store.createJob({ id: 'held', status: 'held', label: 'Practice take' }, new Blob(['held audio'], { type: 'audio/wav' }), jobProvenance);
  const archive = await source.store.exportArchive();

  const target = await setup();
  assert.deepEqual(await restoredRecordings(target.store, archive), { added: 5, skipped: 0 });
  // Every restored job is an error that Studio lists with Retry; one that was not analyzed says so.
  assert.deepEqual((await target.store.listJobs()).map(job => [job.id, job.status, job.error?.code ?? null]).sort(), [
    ['cancelled', 'error', 'CANCELLED'],
    ['failed', 'error', 'DECODE'],
    ['held', 'error', 'NOT_ANALYZED'],
    ['queued', 'error', 'NOT_ANALYZED'],
  ]);
  assert.equal(await (await target.store.jobAudio('failed')).text(), 'failed audio');
  assert.equal((await target.store.jobAudio('cancelled')).type, 'audio/webm');
  assert.equal(await (await target.store.jobAudio('held')).text(), 'held audio');
  assert.deepEqual((await target.store.getJobRecord('failed')).provenance, jobProvenance);
  // The restored failed recording can be analyzed again.
  await target.store.retryJob('failed');
  const retried = await target.store.claimJob('failed', 'tab-b');
  assert.ok(retried);
  assert.equal(await retried.audio.text(), 'failed audio');
  await retried.release();
  // One file per recording: the saved session's and the four jobs'.
  await target.store.recover();
  assert.equal(target.blobs.files.size, 5);

  await assert.rejects(restoreArchive(target.store, archive), { code: 'ARCHIVE_DUPLICATE' });
  assert.deepEqual(await restoredRecordings(target.store, archive, { duplicates: 'skip' }), { added: 0, skipped: 5 });
  source.store.close(); target.store.close();
});

test('a deleted failed recording is not restored by import, and a selective export leaves out recordings without a session', async () => {
  const source = await setup();
  await saved(source.store);
  await source.store.createJob({ id: 'failed', status: 'queued' }, new Blob(['failed audio'], { type: 'audio/wav' }), jobProvenance);
  await source.store.cancelJob('failed');
  const archive = await source.store.exportArchive();
  const selective = await setup();
  assert.deepEqual(await restoredRecordings(selective.store, await source.store.exportArchive(['one'])), { added: 1, skipped: 0 });
  assert.deepEqual(await selective.store.listJobs(), []);
  const target = await setup();
  assert.deepEqual(await restoredRecordings(target.store, archive), { added: 2, skipped: 0 });
  await target.store.deleteSession('failed');
  await target.store.deleteSession('one');
  await assert.rejects(restoreArchive(target.store, archive), { code: 'SESSION_DELETED' });
  assert.deepEqual(await restoredRecordings(target.store, archive, { duplicates: 'skip' }), { added: 0, skipped: 2 });
  assert.deepEqual(await target.store.listJobs(), []);
  source.store.close(); selective.store.close(); target.store.close();
});

test('a session saved without an analysis comes through import and a second export without a report', async () => {
  const source = await setup();
  await saved(source.store);
  // The installed app writes such a row for a session moved from its old history file.
  const archive = await rewriteArchive(await source.store.exportArchive(), manifest => {
    const [row] = manifest.sessions;
    manifest.sessions.push({ ...row, session: { ...row.session, id: 'older', has_audio: false }, resultId: null, audioId: null, audioType: null });
  });
  const middle = await setup();
  assert.deepEqual(await restoredRecordings(middle.store, archive), { added: 2, skipped: 0 });
  const target = await setup();
  assert.deepEqual(await restoredRecordings(target.store, await middle.store.exportArchive()), { added: 2, skipped: 0 });
  assert.equal((await target.store.getSession('older')).result, null);
  assert.equal((await target.store.getSession('one')).result?.analysis.pitch?.median, 200);
  source.store.close(); middle.store.close(); target.store.close();
});

test('corrupt, truncated, unsupported, and oversized manifests leave no visible imported data', async () => {
  const source = await setup();
  await saved(source.store);
  const archive = await source.store.exportArchive();
  const bytes = new Uint8Array(await archive.arrayBuffer());
  bytes[bytes.length - 1] ^= 1;
  const target = await setup();
  for (const invalid of [new Blob([bytes]), archive.slice(0, archive.size - 1), new Blob(['unsupported-format'])]) {
    await assert.rejects(restoreArchive(target.store, invalid), { code: 'ARCHIVE_INVALID' });
  }
  const header = new Uint8Array(await archive.slice(0, 12).arrayBuffer());
  new DataView(header.buffer).setUint32(8, ARCHIVE_LIMITS.manifestBytes + 1, false);
  await assert.rejects(restoreArchive(target.store, new Blob([header])), { code: 'ARCHIVE_INVALID' });
  assert.deepEqual(await target.store.listSessionSummaries(), []);
  assert.equal((await target.store.getPreferences()).revision, 0);
  assert.equal(target.blobs.files.size, 0);
  source.store.close(); target.store.close();
});

test('import quota exhaustion cleans staged audio and preserves destination preferences', async () => {
  const source = await setup();
  await saved(source.store);
  const target = await setup();
  await target.store.patchPreferences({ display: { resonance_unit: 'dispersion_hz' } }, 0);
  target.blobs.quota = 0;
  await assert.rejects(restoreArchive(target.store, await source.store.exportArchive()), { code: 'STORAGE_QUOTA' });
  assert.deepEqual(await target.store.listSessionSummaries(), []);
  assert.equal((await target.store.getPreferences()).revision, 1);
  source.store.close(); target.store.close();
});

test('a deleted practice record or speaker reference stays deleted when any backup is imported', async () => {
  const reference = (name: string) => ({ name, created_at: `2026-09-22T00:00:0${name.length}Z`, source_sha256: name, speaker: { embedding: [name.length] } });
  const source = await setup();
  for (const id of ['kept', 'deleted']) await source.store.createPracticeRecord(practice(id));
  await source.store.putSetting('speaker-references', [reference('me'), reference('old')]);
  const older = await source.store.exportArchive();
  const target = await setup();
  await restoreArchive(target.store, older);
  const history = new BrowserSpeakerHistory(target.store, null as never);
  await target.store.deletePracticeRecord('deleted');
  await history.deleteReference('old');

  await restoreArchive(target.store, older, { duplicates: 'skip' });
  assert.deepEqual((await target.store.listPracticeRecords()).map(row => row.id), ['kept']);
  assert.deepEqual((await history.listReferences()).references.map(row => row.name), ['me']);

  // The source device never deleted them, so its newer backup still has them next to new items.
  await source.store.createPracticeRecord(practice('new'));
  await source.store.updateSetting<unknown[]>('speaker-references', rows => [...rows ?? [], reference('added')]);
  await restoreArchive(target.store, await source.store.exportArchive(), { duplicates: 'skip' });
  assert.deepEqual((await target.store.listPracticeRecords()).map(row => row.id).sort(), ['kept', 'new']);
  assert.deepEqual((await history.listReferences()).references.map(row => row.name), ['me', 'added']);

  // A reference enrolled at another time under a deleted name is a different item and is imported.
  const other = await setup();
  await other.store.putSetting('speaker-references', [{ ...reference('old'), created_at: '2026-09-23T00:00:00Z' }]);
  await restoreArchive(target.store, await other.store.exportArchive(), { duplicates: 'skip' });
  assert.deepEqual((await history.listReferences()).references.map(row => [row.name, row.created_at]).at(-1), ['old', '2026-09-23T00:00:00Z']);
  source.store.close(); target.store.close(); other.store.close();
});

test('shared imported audio stays readable until its final recording is deleted', async () => {
  const source = await setup();
  await saved(source.store);
  const archive = await rewriteArchive(await source.store.exportArchive(), manifest => {
    manifest.sessions.push({ ...manifest.sessions[0], session: { ...manifest.sessions[0].session, id: 'shared' } });
  });
  const target = await setup();
  await restoreArchive(target.store, archive);
  await target.store.deleteSession('one');
  assert.equal(await (await target.store.sessionAudio('shared')).text(), 'recording');
  assert.equal(target.blobs.files.size, 1);
  await target.store.deleteSession('shared');
  assert.equal(target.blobs.files.size, 0);
  assert.equal((await target.store.all('staging')).length, 0);
  source.store.close(); target.store.close();
});

test('unsupported manifest versions and invalid practice metadata fail before staging', async () => {
  const source = await setup();
  await saved(source.store);
  const archive = await source.store.exportArchive();
  const target = await setup();
  for (const change of [
    (manifest: any) => { manifest.version = 999; },
    (manifest: any) => { manifest.preferences.target_overrides = { f0: { low: 300, high: 100 } }; },
    (manifest: any) => { manifest.preferences.layout = { practice: [{ id: 'bad', type: 'unknown' }] }; },
    (manifest: any) => { manifest.preferences.display = { resonance_unit: 'invalid' }; },
    (manifest: any) => { manifest.settings.push({ key: 'practice-record:invalid', value: { id: 'other' } }); },
    (manifest: any) => { manifest.sessions[0].audioId = 'missing'; },
    (manifest: any) => { manifest.sessions[0].session.result = report; },
    (manifest: any) => { manifest.sessions[0].resultId = manifest.sessions[0].audioId; },
    (manifest: any) => { manifest.jobs = [{ job: { id: 'job', status: 'error' }, audioId: 'missing', audioType: 'audio/wav', provenance: jobProvenance, sessionId: 'job' }]; },
    (manifest: any) => { manifest.jobs = [{ job: { id: 'job', status: 'done' }, audioId: manifest.artifacts[0].id, audioType: 'audio/wav', provenance: jobProvenance, sessionId: 'job' }]; },
    (manifest: any) => { manifest.jobs = [{ job: { id: 'one', status: 'error' }, audioId: manifest.artifacts[0].id, audioType: 'audio/wav', provenance: jobProvenance, sessionId: 'one' }]; },
    (manifest: any) => { manifest.jobs = [{ job: { id: 'job', status: 'error' }, audioId: manifest.artifacts[0].id, audioType: 'audio/wav', provenance: jobProvenance, sessionId: 'other' }]; },
    (manifest: any) => { manifest.jobs = [{ job: { id: 'job', status: 'error' }, audioId: manifest.artifacts[0].id, audioType: 'audio/wav', provenance, sessionId: 'job' }]; },
  ]) {
    await assert.rejects(restoreArchive(target.store, await rewriteArchive(archive, change)), ApplicationError);
    assert.equal(target.blobs.files.size, 0);
    assert.deepEqual(await target.store.listSessionSummaries(), []);
  }
  source.store.close(); target.store.close();
});

test('a restore adds no vector for a local or deleted recording, and the backup\'s preferences replace the local ones', async () => {
  const source = await setup();
  for (const id of ['one', 'two', 'three']) await saved(source.store, id);
  await source.store.putSetting('speaker-embeddings', ['one', 'two', 'three'].map((id, index) => ({ session_id: id, speaker: { embedding: [index] } })));
  await source.store.putSetting('app-config', { ...catalogs.config, goal_profile: 'masculine' });
  await source.store.patchPreferences({ display: { resonance_unit: 'dispersion_hz', default_timeline_zoom: 'full' } }, 0);
  const target = await setup();
  await restoreArchive(target.store, await source.store.exportArchive(['one', 'two']));
  await target.store.deleteSession('one');
  await target.store.updateSetting<Array<{ session_id: string }>>('speaker-embeddings', rows => [
    ...(rows ?? []).filter(row => row.session_id !== 'two'), { session_id: 'two', speaker: { embedding: [9] } } as { session_id: string },
  ]);
  await target.store.putSetting('app-config', catalogs.config);
  await target.store.patchPreferences({ display: { resonance_unit: 'vtl_cm' } }, (await target.store.getPreferences()).revision);

  assert.deepEqual(await restoredRecordings(target.store, await source.store.exportArchive(), { duplicates: 'skip' }), { added: 1, skipped: 2 });
  assert.deepEqual(await target.store.getSetting('speaker-embeddings'), [
    { session_id: 'two', speaker: { embedding: [9] } },
    { session_id: 'three', speaker: { embedding: [2] } },
  ]);
  // 'masculine' is no goal profile of this build and the source never chose one, so the config stays.
  assert.deepEqual(await target.store.getSetting('app-config'), catalogs.config);
  assert.deepEqual((await target.store.getPreferences()).value.display, { resonance_unit: 'dispersion_hz', default_timeline_zoom: 'full' });
  await assert.rejects(target.store.getSession('one'), { code: 'NOT_FOUND' });
  source.store.close(); target.store.close();
});

test('selective export carries only the selected recordings and their speaker vectors', async () => {
  const source = await setup();
  await saved(source.store, 'one');
  await saved(source.store, 'two');
  await source.store.putSetting('speaker-embeddings', [{ session_id: 'one', speaker: { embedding: [1] } }, { session_id: 'two', speaker: { embedding: [2] } }]);
  await source.store.putSetting('speaker-references', [{ name: 'me', speaker: { embedding: [3] } }]);
  await source.store.patchPreferences({ display: { resonance_unit: 'vtl_cm' } }, 0);
  const target = await setup();
  assert.deepEqual(await restoredRecordings(target.store, await source.store.exportArchive(['two'])), { added: 1, skipped: 0 });
  assert.deepEqual((await target.store.listSessionSummaries()).map(row => row.summary.id), ['two']);
  assert.deepEqual(await target.store.getSetting('speaker-embeddings'), [{ session_id: 'two', speaker: { embedding: [2] } }]);
  assert.equal(await target.store.getSetting('speaker-references'), undefined);
  assert.deepEqual((await target.store.getPreferences()).value, { schema_version: 2 });
  source.store.close(); target.store.close();
});
