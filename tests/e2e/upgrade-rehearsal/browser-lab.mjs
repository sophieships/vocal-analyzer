// What the browser upgrade rehearsal needs: the published releases built from their Git tags, a
// year of use, whole-profile snapshots, and ways to stop an upgrade part way.
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { cpSync, mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { chromium } from '@playwright/test';
import { fakeMicrophoneArgs, playTone } from '../browsers.mjs';
import { skipFirstRun } from '../fixtures.mjs';
import { ROOT } from '../release-fixture.mjs';
import { readRelease } from '../releases.mjs';
import { recordPlayback } from '../runtime/studio.mjs';
import { SPEECH_REPORT } from '../seed.mjs';
import { tempRoot } from '../temp-root.mjs';

export const sha256 = (bytes) => createHash('sha256').update(bytes).digest('hex');

let work;
const workDirectory = () => (work ??= mkdtempSync(resolve(tempRoot(), 'vocal-rehearsal-')));
export const removeWork = () => work && rmSync(work, { recursive: true, force: true });

// The browser release that `tree` builds: its own application, storage and service worker. The
// analyzer is a stand-in that answers with a saved report, because the rehearsal is about data an
// older build stored, not about measuring speech.
async function release(tree, id) {
  const fixture = await import(pathToFileURL(resolve(tree, 'tests/e2e/release-fixture.mjs')).href);
  const paths = Object.fromEntries(
    ['app', 'docs', 'runtime', 'output'].map((name) => [name, resolve(workDirectory(), id, name)])
  );
  fixture.buildBrowserApp(paths.app);
  await fixture.writeDocsFixture(paths.docs);
  await fixture.writeRuntimeFixture(paths.runtime, {
    runtimeId: `rehearsal-${id}`,
    pyodide: true,
    analysis: SPEECH_REPORT,
  });
  const result = fixture.assemble(paths);
  if (result.status !== 0) throw new Error(`Release assembly failed:\n${result.stderr}`);
  return readRelease(paths.output);
}

// A folder of releases this module assembled before, named by tag and `current`, saves the builds
// when several rehearsals run side by side.
const assembled = process.env.VOCAL_ANALYZER_REHEARSAL_RELEASES;

export const currentRelease = () =>
  assembled ? readRelease(resolve(assembled, 'current')) : release(ROOT, 'current');

export async function publishedRelease(tag) {
  if (assembled) return readRelease(resolve(assembled, tag));
  const directory = resolve(workDirectory(), `${tag}-tree`);
  mkdirSync(resolve(directory, 'source'), { recursive: true });
  const archive = resolve(directory, 'source.tar');
  execFileSync('git', ['archive', '--output', archive, tag], { cwd: ROOT });
  execFileSync('tar', ['-xf', archive, '-C', resolve(directory, 'source')]);
  // Installed packages resolve from the parent, so Vite keeps a private build cache.
  symlinkSync(resolve(ROOT, 'node_modules'), resolve(directory, 'node_modules'), 'dir');
  return release(resolve(directory, 'source'), tag);
}

// One person's browser: a profile folder that outlives the browser process. `init` runs in every
// page before the application's scripts.
export async function openBrowser(profile, executablePath, init) {
  const context = await chromium.launchPersistentContext(profile, {
    executablePath,
    args: fakeMicrophoneArgs(),
    reducedMotion: 'reduce',
    viewport: { width: 1280, height: 900 },
  });
  const problems = [];
  context.on('weberror', (error) => problems.push(`page error: ${error.error().message}`));
  context.on('console', (message) => {
    if (message.type() === 'error') problems.push(`console: ${message.text()}`);
  });
  await context.addInitScript(skipFirstRun);
  await playTone(context, [[200, 1]]);
  await recordPlayback(context);
  if (init) await context.addInitScript(init.script, init.argument);
  return { context, problems, profile };
}

export const newProfile = (name) => mkdtempSync(resolve(workDirectory(), `profile-${name}-`));
export function copyProfile(from, name) {
  const to = newProfile(name);
  cpSync(from, to, { recursive: true });
  return to;
}

// Ends the browser as a crash or a power cut does. Every process of a browser names its profile,
// and no other process does.
export function killBrowser({ profile }) {
  execFileSync('pkill', ['-KILL', '-f', `user-data-dir=${profile}`]);
}

// Everything the site keeps: each row of each store of each database, each file, and localStorage.
// A stored Blob or byte array reads as its hash, and as its JSON when it holds a report.
export const snapshot = (page) =>
  page.evaluate(async () => {
    const done = (request) =>
      new Promise((resolve, reject) => {
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
      });
    const hash = async (bytes) =>
      Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)), (byte) =>
        byte.toString(16).padStart(2, '0')
      ).join('');
    const plain = async (value) => {
      if (value instanceof Blob) {
        const bytes = await value.arrayBuffer();
        const blob = { type: value.type, sha256: await hash(bytes) };
        if (value.type === 'application/json')
          blob.json = JSON.parse(new TextDecoder().decode(bytes));
        return { $blob: blob };
      }
      if (value instanceof ArrayBuffer || ArrayBuffer.isView(value))
        return { $bytes: await hash(value) };
      if (Array.isArray(value)) return Promise.all(value.map(plain));
      if (value && typeof value === 'object')
        return Object.fromEntries(
          await Promise.all(Object.entries(value).map(async ([k, v]) => [k, await plain(v)]))
        );
      return value;
    };
    const databases = {};
    for (const { name, version } of await indexedDB.databases()) {
      const db = await done(indexedDB.open(name));
      const stores = {};
      for (const store of db.objectStoreNames) {
        const tx = db.transaction(store).objectStore(store);
        const [keys, rows] = await Promise.all([done(tx.getAllKeys()), done(tx.getAll())]);
        stores[store] = Object.fromEntries(
          await Promise.all(rows.map(async (row, n) => [JSON.stringify(keys[n]), await plain(row)]))
        );
      }
      db.close();
      databases[name] = { version, stores };
    }
    const files = {};
    const walk = async (directory, path) => {
      for await (const [name, handle] of directory.entries()) {
        if (handle.kind === 'directory') await walk(handle, `${path}${name}/`);
        else files[path + name] = await hash(await (await handle.getFile()).arrayBuffer());
      }
    };
    await walk(await navigator.storage.getDirectory(), '');
    return { databases, files, local: { ...localStorage } };
  });

const canonical = (value) =>
  JSON.stringify(value, (_key, entry) =>
    entry && typeof entry === 'object' && !Array.isArray(entry)
      ? Object.fromEntries(Object.entries(entry).sort(([a], [b]) => (a < b ? -1 : 1)))
      : entry
  );

// The paths at which two rows differ, with array positions as `[]` so that one change in many
// rows reads as one line.
function changes(before, after, path = '') {
  if (canonical(before) === canonical(after)) return [];
  const object = (value) => value && typeof value === 'object';
  if (!object(before) || !object(after))
    return [
      `${path || '(row)'} ${after === undefined ? 'removed' : before === undefined ? 'added' : 'changed'}`,
    ];
  return [...new Set([...Object.keys(before), ...Object.keys(after)])].flatMap((key) =>
    changes(before[key], after[key], Array.isArray(before) ? `${path}[]` : `${path}.${key}`)
  );
}

// One line per kind of difference: `store: path removed (N rows)`.
export function compare(before, after) {
  const counts = new Map();
  const note = (line) => counts.set(line, (counts.get(line) ?? 0) + 1);
  const rows = (name, from = {}, to = {}) => {
    for (const key of new Set([...Object.keys(from), ...Object.keys(to)])) {
      if (!(key in to)) note(`${name}: LOST`);
      else if (!(key in from)) note(`${name}: new`);
      else for (const line of new Set(changes(from[key], to[key]))) note(`${name}: ${line}`);
    }
  };
  for (const name of new Set([...Object.keys(before.databases), ...Object.keys(after.databases)])) {
    const [from, to] = [before.databases[name], after.databases[name]];
    if (from?.version !== to?.version) note(`${name}: version ${from?.version} to ${to?.version}`);
    for (const store of new Set([
      ...Object.keys(from?.stores ?? {}),
      ...Object.keys(to?.stores ?? {}),
    ]))
      rows(`${name}/${store}`, from?.stores[store], to?.stores[store]);
  }
  rows('files', before.files, after.files);
  rows('localStorage', before.local, after.local);
  return [...counts].map(([line, count]) => `${line} (${count})`).sort();
}

export const counts = (snap) =>
  Object.fromEntries([
    ...Object.entries(snap.databases).flatMap(([name, { stores }]) =>
      Object.entries(stores).map(([store, rows]) => [`${name}/${store}`, Object.keys(rows).length])
    ),
    ['files', Object.keys(snap.files).length],
  ]);

const wav = (data) => {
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
  return Buffer.concat([header, data]);
};
// Two seconds of a tone, so that every recording has audio of its own.
const tone = (hz) => {
  const data = Buffer.alloc(64_000);
  for (let n = 0; n < 32_000; n++)
    data.writeInt16LE(Math.round(6_000 * Math.sin((2 * Math.PI * hz * n) / 16_000)), n * 2);
  return wav(data);
};

const LABELS = [
  'Morgenlektüre — Straße',
  '朝の練習',
  'تمرين الصباح',
  'café 🎤 «été»',
  null,
  'week',
];
const uuid = (kind, n) => `${kind}-0000-4000-8000-${String(n).padStart(12, '0')}`;
export const YEAR = { recordings: 70, practice: 120, analyzedPractice: 40 };
export const medianOf = (n) => 150 + n;

// A backup of a year: recordings with their own audio, date, label and reading, two of them with
// corrected words; practice takes, some with an analysis; a pitch band, a resonance unit and a goal.
export function yearBackup(now = Date.now()) {
  const day = (ago) => new Date(now - ago * 86_400_000).toISOString();
  const artifacts = [];
  const sessions = Array.from({ length: YEAR.recordings }, (_, n) => {
    const audio = tone(120 + n * 3);
    artifacts.push({ id: `audio-${n}`, audio });
    const result = structuredClone(SPEECH_REPORT);
    Object.assign(result.analysis.pitch, { median: medianOf(n), mean: medianOf(n) + 1.5 });
    result.analysis.formants.formant_dispersion_hz = 1050 + n;
    result.analysis.formants.whole_recording.formant_dispersion_hz = 1050 + n;
    // Lists and headlines read the metric entries, the rest of the report reads the analysis.
    for (const metric of result.metrics) {
      if (metric.key === 'f0') metric.value = medianOf(n);
      if (metric.key === 'formant_dispersion') metric.value = 1050 + n;
    }
    result.analysis.timestamp = day(365 - n * 5);
    const recordId = n < YEAR.analyzedPractice ? uuid('c0ffee00', n * 3) : undefined;
    const label = LABELS[n % LABELS.length];
    const words = result.transcript.segments;
    return {
      recordId,
      audioId: `audio-${n}`,
      audioType: 'audio/wav',
      session: {
        id: uuid('5e551000', n),
        filename: n % 7 ? `take ${n}.wav` : `Aufnahme ${n} – früh.wav`,
        label: label && `${label} ${n}`,
        timestamp: day(365 - n * 5),
        has_audio: true,
        result,
      },
      ...(n === 60 || n === 61
        ? {
            editedTranscript: {
              schema: 1,
              edited_at: day(20),
              whisper_words: words.map(({ text, start, end }) => ({ text, start, end })),
              words: words.map(({ text, start, end }, at) => ({
                text: at === 1 ? 'öf' : text,
                start,
                end,
                changed: at === 1,
              })),
              consumed_by: null,
            },
          }
        : {}),
      provenance: {
        settings: {},
        config: {},
        profile: {},
        runtime: { id: 'rehearsal', version: '1' },
        models: [],
      },
    };
  });
  const settings = Array.from({ length: YEAR.practice }, (_, n) => ({
    key: `practice-record:${uuid('c0ffee00', n)}`,
    value: {
      id: uuid('c0ffee00', n),
      timestamp: day(365 - n * 3),
      duration_seconds: 5 + (n % 20),
      percent_in_target: n % 100,
      exercise: n % 4 ? 'Read a passage' : 'Resonance target',
      exercise_id: n % 4 ? 'phrase-read' : 'resonance-target',
      exercise_adherence: null,
      dispersion_estimator: n % 4 ? null : 'live_lpc_f1_f3_v1',
      median_pitch_hz: 170 + (n % 40),
      median_dispersion_hz: n % 4 ? null : 1100 + n,
      target_low: 172,
      target_high: 214,
      session_id: null,
      self_rating: null,
      feedback_mode: ['guide', 'glance', 'blind'][n % 3],
      stage_kind: null,
      plan_id: null,
    },
  }));
  settings.push({
    key: 'app-config',
    value: {
      goal_profile: 'androgynous_reference',
      goal_profile_chosen: true,
      show_classification: false,
      analysis_settings: { pitch_floor: 85, pitch_ceiling: 500 },
    },
  });
  const body = JSON.stringify({
    format: 'vocal-analyzer-backup',
    version: 1,
    sessions,
    preferences: {
      schema_version: 2,
      display: { resonance_unit: 'vtl_cm', default_timeline_zoom: 'full' },
      target_overrides: { pitch: { low: 172, high: 214, anchor: 185 } },
      surface_display: { practice: { feedback_mode: 'glance', chant_level: 3, tour_seen: true } },
    },
    settings,
    artifacts: artifacts.map(({ id, audio }) => ({
      id,
      byteLength: audio.length,
      mediaType: 'audio/wav',
      sha256: sha256(audio),
    })),
  });
  const envelope = Buffer.from(JSON.stringify({ body, sha256: sha256(body) }));
  const length = Buffer.alloc(4);
  length.writeUInt32BE(envelope.length);
  return {
    name: 'year.vab',
    mimeType: 'application/octet-stream',
    buffer: Buffer.concat([
      Buffer.from('VABAK001'),
      length,
      envelope,
      ...artifacts.map(({ audio }) => audio),
    ]),
  };
}
export const speech = (path) => readFileSync(path);

export const HELD = 'rehearsal: the upgrade is held';
// Holds the store's upgrade once, at its `write`th row write. `block` stops the page's only
// thread there, so exactly that many writes were asked for when the browser dies. `spin` lets the
// upgrade ask for every write but keeps its transaction from finishing, so the page still answers
// a close or a reload.
export const holdUpgrade = (argument) => ({
  argument: { ...argument, held: HELD },
  script: ({ write, hold, held }) => {
    let tx = null;
    let writes = 0;
    const trip = () => {
      if (!tx || localStorage.getItem('rehearsal-held')) return;
      localStorage.setItem('rehearsal-held', '1');
      console.info(`${held} after ${writes} writes`);
      if (hold === 'block') {
        const until = performance.now() + 30_000;
        while (performance.now() < until);
      } else {
        const store = tx.objectStore('settings');
        const again = () => {
          store.get('rehearsal').onsuccess = again;
        };
        again();
      }
    };
    const count = (prototype, method, transactionOf) => {
      const original = prototype[method];
      prototype[method] = function (...args) {
        const request = original.apply(this, args);
        if (tx && transactionOf(this) === tx && ++writes === write) trip();
        return request;
      };
    };
    count(IDBObjectStore.prototype, 'put', (store) => store.transaction);
    count(IDBCursor.prototype, 'update', (cursor) => cursor.source.transaction);
    const open = IDBFactory.prototype.open;
    IDBFactory.prototype.open = function (...args) {
      const opening = open.apply(this, args);
      if (args[0] === 'vocal-analyzer')
        opening.addEventListener('upgradeneeded', ({ oldVersion }) => {
          if (!oldVersion) return;
          tx = opening.transaction;
          if (write === 0) trip();
        });
      return opening;
    };
  },
});
