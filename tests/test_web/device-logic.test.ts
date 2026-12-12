import { storedFileExtension } from '../../web/app/application/audio-layout';
import assert from 'node:assert/strict';
import test from 'node:test';
import * as L from '../../web/app/packages/device-logic';
import type { RuntimeManifest } from '../../web/app/packages/manifest';
import type { InstallProgress } from '../../web/app/packages/installer';
import { showRuntimeDownload } from '../../web/app/runtime-download';

const asset = (path: string, size_bytes: number, uncompressed_size_bytes?: number) => ({
  path,
  sha256: '0'.repeat(64),
  size_bytes,
  uncompressed_size_bytes,
});
const runtime = {
  schema_version: 1,
  runtime_id: 'runtime-1',
  versions: {},
  pyodide: { index_url: 'pyodide/', files: [asset('pyodide.wasm', 9_000_000, 20_000_000)] },
  parselmouth: asset('parselmouth.whl', 4_000_000, 5_000_000),
  application: { ...asset('app.whl', 300_000), source_revision: 'x', worker_protocol_version: 1 },
  source: asset('source.tar', 90_000_000),
  build_record: asset('build.json', 1_000),
} as RuntimeManifest;

test('package sizes count the runtime files and use decimal units', () => {
  assert.equal(L.formatBytes(512), '512 bytes');
  assert.equal(L.formatBytes(25_300_000), '25 MB');
  assert.equal(L.formatBytes(2_500_000), '2.5 MB');
  assert.equal(L.formatBytes(1_200_000_000), '1.2 GB');
  assert.deepEqual(L.packageSizes(runtime), { download: 13_300_000, unpacked: 25_300_000 });
});

test('a download range names the unit once when both ends share it', () => {
  assert.equal(L.formatByteRange(18_000_000, 42_000_000), '18 of 42 MB');
  assert.equal(L.formatByteRange(0, 42_000_000), '0 of 42 MB');
  assert.equal(L.formatByteRange(800_000, 42_000_000), '800 KB of 42 MB');
  assert.equal(L.formatByteRange(5_000_000, 5_000_000), '5.0 of 5.0 MB');
});

test('stored-file extensions follow the audio format', () => {
  const bytes = (text: string) => new TextEncoder().encode(text);
  assert.equal(storedFileExtension(bytes('RIFF\0\0\0\0WAVEfmt ')), '.wav');
  assert.equal(storedFileExtension(bytes('OggS\0')), '.ogg');
  assert.equal(storedFileExtension(new Uint8Array([0x1a, 0x45, 0xdf, 0xa3, 1])), '.webm');
  assert.equal(storedFileExtension(bytes('\0\0\0 ftypM4A ')), '.m4a');
  assert.equal(storedFileExtension(bytes('ID3\u0004')), '.mp3');
  assert.equal(storedFileExtension(bytes('{"model":1}')), '.bin');
});

test('the status shows the runtime download and clears only its own text', () => {
  let listener!: (progress: InstallProgress) => void;
  const status = { textContent: 'Ready' };
  showRuntimeDownload(
    {
      watchRuntimeDownload: (callback) => {
        listener = callback;
        return () => {};
      },
    },
    status
  );
  const progress = { id: 'runtime-1', totalBytes: 25_000_000 };
  listener({ ...progress, state: 'downloading', receivedBytes: 5_000_000 });
  assert.equal(status.textContent, 'Downloading the analyzer: 5.0 MB of 25 MB');
  listener({ ...progress, state: 'verifying', receivedBytes: 25_000_000 });
  assert.match(status.textContent!, /Checking.*25 MB/);
  listener({ ...progress, state: 'installed', receivedBytes: 25_000_000 });
  assert.equal(status.textContent, '');
  listener({ ...progress, state: 'downloading', receivedBytes: 0 });
  status.textContent = 'Analysis failed: file is empty';
  listener({ ...progress, state: 'failed', receivedBytes: 0 });
  assert.equal(status.textContent, 'Analysis failed: file is empty');
});

test('the restore sheet and statuses name each kind once, and say when nothing is added or replaced', () => {
  const none = { sessions: 0, unfinished_analyses: 0, practice_records: 0, speaker_references: 0 };
  const plan = { dry_run: true, backup_version: 4, added: none, skipped: none, replaced: [] };
  assert.deepEqual(L.restoreConfirm(plan), {
    title: 'Restore this backup?',
    body: 'Adds nothing new. Replaces none of your settings. Undo takes it back right after.',
    confirmLabel: 'Restore',
    cancelLabel: 'Cancel',
  });
  const added = { sessions: 3, unfinished_analyses: 1, practice_records: 0, speaker_references: 2 };
  assert.equal(
    L.restoreConfirm({
      ...plan,
      added,
      skipped: { ...none, practice_records: 2 },
      replaced: ['settings.sibilant_method'],
    }).body,
    'Adds 3 recordings, 1 recording whose analysis did not finish and 2 speaker references. Skips 2 practice records already on this device or deleted here. ' +
      "Replaces your sibilant analysis with the backup's. Undo takes it back right after."
  );
  assert.equal(
    L.restoreConfirm({
      ...plan,
      added: { ...none, sessions: 22, practice_records: 7 },
      replaced: [
        'preferences.layout',
        'preferences.surface_display',
        'settings.goal_profile',
        'settings.show_classification',
      ],
    }).body,
    "Adds 22 recordings and 7 practice records. Replaces these with the backup's: your Practice layout, your Practice feedback and your profile. " +
      'Undo takes it back right after.'
  );
  assert.equal(
    L.restoreConfirm({ ...plan, replaced: ['settings.show_classification'] }).body,
    'Adds nothing new. Replaces none of your settings. Undo takes it back right after.'
  );
  assert.equal(
    L.restoreSummary({ ...plan, dry_run: false }),
    'Restored the backup; it added nothing new.'
  );
  assert.equal(
    L.undoSummary([], {
      removed: { recordings: 0, practice_records: 0, speaker_references: 0 },
      kept: [],
    }),
    'Undid the restore.'
  );
  assert.equal(
    L.undoSummary(['preferences.layout', 'settings.formant_mode', 'settings.show_classification'], {
      removed: { recordings: 1, practice_records: 0, speaker_references: 1 },
      kept: ['preferences.layout'],
    }),
    'Undid the restore. Removed 1 recording and 1 speaker reference. Put back your formant mode. Kept your Practice layout, changed after the restore.'
  );
  // The installed app's undo names a kept setting as the restore did in `replaced`.
  assert.equal(
    L.undoSummary(
      [
        'preferences.target_overrides',
        'preferences.display',
        'settings.goal_profile',
        'settings.show_classification',
      ],
      {
        removed: { recordings: 2, practice_records: 1, speaker_references: 1 },
        kept: ['settings.goal_profile'],
      }
    ),
    'Undid the restore. Removed 2 recordings, 1 practice record and 1 speaker reference. Put back your bands and your display choices. ' +
      'Kept your profile, changed after the restore.'
  );
});
