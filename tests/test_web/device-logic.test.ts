import assert from 'node:assert/strict';
import test from 'node:test';
import * as L from '../../web/app/device-logic';
import type { ModelManifest, RuntimeManifest } from '../../web/app/packages/manifest';
import type { InstallProgress } from '../../web/app/packages/installer';
import { showRuntimeDownload } from '../../web/app/runtime-download';

const asset = (path: string, size_bytes: number, uncompressed_size_bytes?: number) =>
  ({ path, sha256: '0'.repeat(64), size_bytes, uncompressed_size_bytes });
const runtime = {
  schema_version: 1, runtime_id: 'runtime-1', versions: {},
  pyodide: { index_url: 'pyodide/', files: [asset('pyodide.wasm', 9_000_000, 20_000_000)] },
  parselmouth: asset('parselmouth.whl', 4_000_000, 5_000_000), application: { ...asset('app.whl', 300_000), source_revision: 'x', worker_protocol_version: 1 },
  source: asset('source.tar', 90_000_000), build_record: asset('build.json', 1_000),
} as RuntimeManifest;
const model = { schema_version: 1, kind: 'model', package_id: 'speaker', version: '2', versions: {}, required_capabilities: [],
  assets: [asset('model.onnx', 26_400_000)] } as ModelManifest;

test('sizes are reported in decimal units with the unpacked size of the runtime files, not its source', () => {
  assert.equal(L.formatBytes(512), '512 bytes');
  assert.equal(L.formatBytes(25_300_000), '25 MB');
  assert.equal(L.formatBytes(2_500_000), '2.5 MB');
  assert.equal(L.formatBytes(1_200_000_000), '1.2 GB');
  assert.deepEqual(L.packageSizes(runtime), { download: 13_300_000, unpacked: 25_300_000 });
  assert.match(L.runtimeHelp(25_300_000), /Removing the analysis runtime frees 25 MB\. It downloads again the next time you analyze a recording\./);
  assert.match(L.runtimeHelp(null), /downloads the first time you analyze a recording/);
});

test('packages other than the current runtime say what removal frees and that they cannot be installed again', () => {
  assert.equal(L.packageTitle('speaker@2', model), 'Model package speaker (version 2)');
  assert.match(L.otherPackageHelp(model), /frees 26 MB\. This version of Vocal Analyzer cannot install it again\./);
  assert.equal(L.packageTitle('runtime-0', runtime), 'Previous analysis runtime');
  assert.match(L.otherPackageHelp(runtime), /no longer uses this runtime\. Removing it frees 25 MB/);
  assert.equal(L.packageTitle('speaker@1', null), 'Damaged package speaker@1');
  assert.match(L.otherPackageHelp(null), /no longer verifies/);
  assert.match(L.runtimeHelp('damaged'), /no longer verify; it downloads again the next time you analyze a recording/);
});

test('import summary reports imported and skipped recordings and that local data was kept', () => {
  assert.match(L.importSummary({ imported: 3, skipped: 0 }), /^Imported 3 recordings\. Preferences/);
  const partial = L.importSummary({ imported: 1, skipped: 2 });
  assert.match(partial, /^Imported 1 recording\. Skipped 2 recordings already on this device or deleted here; data saved on this device was not replaced\./);
  assert.match(L.importSummary({ imported: 0, skipped: 1 }), /^No recordings were imported\. Skipped 1 recording /);
});

test('storage use and persistence copy follow the browser report', () => {
  assert.equal(L.usageText({ usage: 42_000_000, quota: 1_200_000_000, persistence: 'best-effort' }), 'Using 42 MB of the 1.2 GB this browser allows for this site.');
  assert.equal(L.usageText({ usage: 42_000_000, quota: null, persistence: 'best-effort' }), 'Using 42 MB.');
  assert.match(L.usageText({ usage: null, quota: null, persistence: 'unavailable' }), /does not report/);
  assert.match(L.persistenceText('persistent'), /will not delete your recordings/);
  assert.match(L.persistenceText('denied'), /did not grant persistent storage/);
  assert.match(L.persistenceText('best-effort'), /not persistent yet/);
});

test('backup and stored-file names carry the right extensions', () => {
  assert.equal(L.backupFilename(new Date('2026-09-22T12:00:00Z')), 'vocal-analyzer-backup-2026-09-22.vab');
  const bytes = (text: string) => new TextEncoder().encode(text);
  assert.equal(L.storedFileExtension(bytes('RIFF\0\0\0\0WAVEfmt ')), '.wav');
  assert.equal(L.storedFileExtension(bytes('OggS\0')), '.ogg');
  assert.equal(L.storedFileExtension(new Uint8Array([0x1a, 0x45, 0xdf, 0xa3, 1])), '.webm');
  assert.equal(L.storedFileExtension(bytes('\0\0\0 ftypM4A ')), '.m4a');
  assert.equal(L.storedFileExtension(bytes('ID3\u0004')), '.mp3');
  assert.equal(L.storedFileExtension(bytes('{"model":1}')), '.bin');
  assert.match(L.unindexedText(1), /^1 stored file has no entry/);
  assert.match(L.unindexedDeleteConfirm(2), /^Delete 2 stored files permanently\?/);
});

test('runtime download status shows progress and total size, then clears', () => {
  const progress = { id: 'runtime-1', receivedBytes: 3_200_000, totalBytes: 25_300_000 };
  assert.equal(L.runtimeDownloadStatus({ ...progress, state: 'downloading' }), 'Downloading the analysis runtime (needed once): 3.2 MB of 25 MB');
  assert.match(L.runtimeDownloadStatus({ ...progress, state: 'verifying' })!, /Checking the analysis runtime download \(25 MB\)/);
  for (const state of ['installed', 'failed', 'cancelled'] as const) assert.equal(L.runtimeDownloadStatus({ ...progress, state }), null);
});

test('the header shows the runtime download and clears only its own text', () => {
  let listener!: (progress: InstallProgress) => void;
  const status = { textContent: 'Ready' as string | null };
  showRuntimeDownload({ watchRuntimeDownload: callback => { listener = callback; return () => {}; } }, status);
  const progress = { id: 'runtime-1', totalBytes: 25_000_000 };
  listener({ ...progress, state: 'downloading', receivedBytes: 5_000_000 });
  assert.equal(status.textContent, 'Downloading the analysis runtime (needed once): 5.0 MB of 25 MB');
  listener({ ...progress, state: 'installed', receivedBytes: 25_000_000 });
  assert.equal(status.textContent, '');
  listener({ ...progress, state: 'downloading', receivedBytes: 0 });
  status.textContent = 'Analysis failed: file is empty';
  listener({ ...progress, state: 'failed', receivedBytes: 0 });
  assert.equal(status.textContent, 'Analysis failed: file is empty');
});
