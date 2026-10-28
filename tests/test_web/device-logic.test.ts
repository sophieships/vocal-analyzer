import assert from 'node:assert/strict';
import test from 'node:test';
import * as L from '../../web/app/packages/device-logic';
import type { RuntimeManifest } from '../../web/app/packages/manifest';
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
  assert.equal(L.storedFileExtension(bytes('RIFF\0\0\0\0WAVEfmt ')), '.wav');
  assert.equal(L.storedFileExtension(bytes('OggS\0')), '.ogg');
  assert.equal(L.storedFileExtension(new Uint8Array([0x1a, 0x45, 0xdf, 0xa3, 1])), '.webm');
  assert.equal(L.storedFileExtension(bytes('\0\0\0 ftypM4A ')), '.m4a');
  assert.equal(L.storedFileExtension(bytes('ID3\u0004')), '.mp3');
  assert.equal(L.storedFileExtension(bytes('{"model":1}')), '.bin');
});

test('the status shows the runtime download and clears only its own text', () => {
  let listener!: (progress: InstallProgress) => void;
  const status = { textContent: 'Ready' as string | null };
  showRuntimeDownload({ watchRuntimeDownload: callback => { listener = callback; return () => {}; } }, status);
  const progress = { id: 'runtime-1', totalBytes: 25_000_000 };
  listener({ ...progress, state: 'downloading', receivedBytes: 5_000_000 });
  assert.equal(status.textContent, 'Downloading the analysis runtime (needed once): 5.0 MB of 25 MB');
  listener({ ...progress, state: 'verifying', receivedBytes: 25_000_000 });
  assert.match(status.textContent!, /Checking.*25 MB/);
  listener({ ...progress, state: 'installed', receivedBytes: 25_000_000 });
  assert.equal(status.textContent, '');
  listener({ ...progress, state: 'downloading', receivedBytes: 0 });
  status.textContent = 'Analysis failed: file is empty';
  listener({ ...progress, state: 'failed', receivedBytes: 0 });
  assert.equal(status.textContent, 'Analysis failed: file is empty');
});
