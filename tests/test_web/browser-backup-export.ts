// Writes a backup made by the browser version's exporter (web/app/storage/interchange.ts) to
// argv[2]: one unnamed session "browser1" whose recording is the 9 bytes "recording".
// tests/test_web/test_backup_restore.py restores it into the installed app.
import assert from 'node:assert/strict';
import { writeFileSync } from 'node:fs';
import { provenance, report, session, setup } from './browser-store-fixture';

async function main(): Promise<void> {
  const target = await setup();
  const { store } = target;
  await store.createJob(
    { id: 'browser1', status: 'queued' },
    new Blob(['recording'], { type: 'audio/wav' }),
    provenance
  );
  const claim = await store.claimJob('browser1', 'tab-a');
  assert.ok(claim);
  // The analysis pipeline stamps every report; the fixture's minimal report leaves it out.
  const result = { ...report, analysis: { ...report.analysis, timestamp: '2026-09-22T00:00:00Z' } };
  assert.equal(
    await store.completeJob('browser1', claim.generation, 'tab-a', {
      ...session('browser1'),
      result,
    }),
    true
  );
  writeFileSync(process.argv[2], new Uint8Array(await (await store.exportArchive()).arrayBuffer()));
  store.close();
}

main().catch((error) => {
  process.stderr.write(String(error?.stack ?? error));
  process.exit(1);
});
