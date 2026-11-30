// Restores the backup file named by argv[2] into a fresh browser store and prints what the restore
// reported and what the store then holds as JSON. tests/test_web/test_backup_export.py runs it on a backup the installed app
// exported, so the browser version's own reader (web/app/storage/archive-format.ts) judges the file.
import { readFileSync } from 'node:fs';
import { setup } from './browser-store-fixture';
import { restoreArchive } from '../../web/app/storage/restore';

async function main(): Promise<void> {
  const target = await setup();
  const { added, skipped, replaced } = await restoreArchive(
    target.store,
    new Blob([readFileSync(process.argv[2])])
  );
  const sessions = [];
  const summaries = new Map(
    (await target.store.listSessionSummaries()).map(({ summary }) => [summary.id, summary])
  );
  for (const id of (await target.store.listSessionIds()).sort()) {
    const row = await target.store.getSessionRecord(id);
    sessions.push({
      id,
      label: row.session.label,
      has_audio: row.session.has_audio,
      has_analysis: summaries.get(id)?.has_analysis ?? null,
      recordId: row.recordId ?? null,
      audio: row.audioId ? (await target.store.sessionAudio(id)).size : null,
      median: row.session.result?.analysis.pitch?.median ?? null,
      edited:
        row.editedTranscript?.words.map((word) => [
          word.text,
          word.start,
          word.end,
          word.changed,
        ]) ?? null,
    });
  }
  const jobs = [];
  for (const job of await target.store.listJobs()) {
    jobs.push({
      id: job.id,
      status: job.status,
      code: job.error?.code ?? null,
      audio: (await target.store.jobAudio(job.id)).size,
    });
  }
  const config = await target.store.getSetting<{ goal_profile: string }>('app-config');
  const references = await target.store.getSetting<Array<{ name: string }>>('speaker-references');
  const embeddings =
    await target.store.getSetting<Array<{ session_id: string }>>('speaker-embeddings');
  process.stdout.write(
    JSON.stringify({
      restored: { added, skipped, replaced },
      sessions,
      jobs,
      preferences: (await target.store.getPreferences()).value,
      goal_profile: config?.goal_profile ?? null,
      references: (references ?? []).map((row) => row.name),
      embeddings: (embeddings ?? []).map((row) => row.session_id),
      practice: (await target.store.listPracticeRecords()).map((record) => ({
        id: record.id,
        session_id: record.session_id,
      })),
    })
  );
  target.store.close();
}

main().catch((error) => {
  process.stderr.write(String(error?.stack ?? error));
  process.exit(1);
});
