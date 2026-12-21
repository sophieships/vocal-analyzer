// Saved recordings for tests that need a library: a browser backup (web/app/storage/BACKUP.md)
// restored in Settings, and the check that the browser can open the application store at all.
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, test } from './fixtures.mjs';

// The report of spikes/fixtures/cmu-slt-a0001.wav without its waveform samples.
export const SPEECH_REPORT = JSON.parse(
  readFileSync(resolve(import.meta.dirname, '../fixtures/web/speech_report.json'), 'utf8')
);

// The canonical 44-byte PCM header and one second of silence at 16 kHz.
export function silentWav() {
  const data = Buffer.alloc(32_000);
  const header = Buffer.alloc(44);
  header.write('RIFF', 0);
  header.writeUInt32LE(36 + data.length, 4);
  header.write('WAVEfmt ', 8);
  header.writeUInt32LE(16, 16);
  header.writeUInt16LE(1, 20);
  header.writeUInt16LE(1, 22);
  header.writeUInt32LE(16_000, 24);
  header.writeUInt32LE(32_000, 28);
  header.writeUInt16LE(2, 32);
  header.writeUInt16LE(16, 34);
  header.write('data', 36);
  header.writeUInt32LE(data.length, 40);
  return { name: 'take.wav', mimeType: 'audio/wav', buffer: Buffer.concat([header, data]) };
}

// A backup file of `sessions` (saved session records), `settings` (stored key and value rows) and
// `preferences` (sections beside schema_version). With `audio`, every session with `has_audio`
// keeps a recording: the silent one above when `audio` is true, or `audio`'s WAV bytes.
export function backupFile(sessions, { audio = false, settings = [], preferences = {} } = {}) {
  const sha256 = (bytes) => createHash('sha256').update(bytes).digest('hex');
  const wav = audio === true ? silentWav().buffer : audio || Buffer.alloc(0);
  const body = JSON.stringify({
    format: 'vocal-analyzer-backup',
    version: 1,
    sessions: sessions.map((session) => ({
      recordId: session.record_id ?? undefined,
      session,
      audioId: audio && session.has_audio ? 'take' : null,
      audioType: audio && session.has_audio ? 'audio/wav' : null,
      provenance: {
        settings: {},
        config: {},
        profile: {},
        runtime: { id: 'seed', version: '1' },
        models: [],
      },
    })),
    preferences: { schema_version: 2, ...preferences },
    settings,
    artifacts: audio
      ? [{ id: 'take', byteLength: wav.length, mediaType: 'audio/wav', sha256: sha256(wav) }]
      : [],
  });
  const envelope = Buffer.from(JSON.stringify({ body, sha256: sha256(body) }));
  const length = Buffer.alloc(4);
  length.writeUInt32BE(envelope.length);
  return {
    name: 'seed.vab',
    mimeType: 'application/octet-stream',
    buffer: Buffer.concat([Buffer.from('VABAK001'), length, envelope, wav]),
  };
}

// A backup of `result` (SPEECH_REPORT unless given) saved as `take-N.wav` (id `take-N`) at each
// timestamp, each with the silent recording.
export function reportBackup(timestamps, result = SPEECH_REPORT, audio = true) {
  return backupFile(
    timestamps.map((timestamp, index) => ({
      id: `take-${index + 1}`,
      filename: `take-${index + 1}.wav`,
      label: null,
      timestamp,
      has_audio: true,
      result,
    })),
    { audio }
  );
}

// SPEECH_REPORT's one phrase twelve times, 4 s apart: twelve rows, more than the transcript window shows.
export function longSpeechReport() {
  const report = structuredClone(SPEECH_REPORT);
  const words = report.transcript.segments;
  report.transcript.segments = Array.from({ length: 12 }, (_, n) =>
    words.map((word) => ({ ...word, start: word.start + 4 * n, end: word.end + 4 * n }))
  ).flat();
  report.transcript.full_text = report.transcript.segments.map((word) => word.text).join(' ');
  report.timeline.duration = 48;
  return report;
}

// SPEECH_REPORT as the browser build gives it, with no transcription: no transcript and no words.
export function untranscribedReport() {
  const report = structuredClone(SPEECH_REPORT);
  report.transcript = null;
  report.transcript_status = { state: 'unavailable' };
  report.timeline.word_segments = [];
  return report;
}

// On a phone, a Settings section other than Profile and bands opens from its Summary row, pressed
// with `pressRow` (a click unless given); one already open stays open.
export async function openSettingsSection(page, title, pressRow = (row) => row.click()) {
  if ((page.viewportSize()?.width ?? 1280) >= 640) return;
  const row = page.getByRole('button', { name: new RegExp(`^${title}`) });
  if ((await row.getAttribute('aria-expanded')) === 'false') await pressRow(row);
}

// Restores `file` in Settings of the site at `origin`, pressing Restore in the Confirm sheet, and
// waits for the confirmation. `pressRow` opens the section on a phone (openSettingsSection).
export async function restoreBackup(page, origin, file, pressRow) {
  await page.goto(`${origin}#settings`);
  await openSettingsSection(page, 'Storage and backup', pressRow);
  await page.getByLabel('Backup file').setInputFiles(file);
  await confirmRestore(page);
  // Opening the section on a phone scrolled the page; the next route starts from the top.
  await page.evaluate(() => window.scrollTo(0, 0));
}

// Presses Restore in the sheet a chosen backup opens and waits until it says what it restored
// (the undo bar's "Restored <file>" is not that line).
export async function confirmRestore(page) {
  await page
    .getByRole('dialog', { name: 'Restore this backup?' })
    .getByRole('button', { name: 'Restore', exact: true })
    .click();
  await expect(page.getByText(/^Restored (\d|the backup;)/)).toBeVisible();
}

// The browser application opens its recording store in the origin private file system when it
// starts. Playwright's WebKit rejects navigator.storage.getDirectory() with UnknownError on
// macOS and has no navigator.storage on Linux, so the pages stay on "Preferences unavailable" and a
// Practice feedback-mode change is reverted. Tests that need a started application skip where
// the origin private file system is unavailable.
export async function skipWithoutFileSystem(page, origin = '/') {
  await page.goto(origin);
  const works = await page.evaluate(
    () =>
      navigator.storage?.getDirectory?.().then(
        () => true,
        () => false
      ) ?? false
  );
  test.skip(!works, 'navigator.storage.getDirectory() fails in this browser build');
}

// The sessions in the application store (web/app/storage/README.md).
export const storedSessions = (page) =>
  page.evaluate(async () => {
    const done = (request) =>
      new Promise((resolve, reject) => {
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
      });
    const db = await done(indexedDB.open('vocal-analyzer'));
    try {
      const rows = await done(db.transaction('sessions').objectStore('sessions').getAll());
      for (const { session } of rows)
        if (session.result instanceof Blob)
          session.result = JSON.parse(await session.result.text());
      return rows;
    } finally {
      db.close();
    }
  });

// The single recording in the application’s origin private file system.
export async function storedAudio(page) {
  const files = await page.evaluate(async () => {
    const directory = await (await navigator.storage.getDirectory()).getDirectoryHandle(
      'vocal-analyzer'
    );
    const audio = [];
    for await (const handle of directory.values()) {
      if (handle.kind !== 'file') continue;
      const file = await handle.getFile();
      const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
      const sha256 = Array.from(new Uint8Array(digest), (b) =>
        b.toString(16).padStart(2, '0')
      ).join('');
      audio.push({ bytes: file.size, sha256 });
    }
    return audio;
  });
  expect(files).toHaveLength(1);
  return files[0];
}
