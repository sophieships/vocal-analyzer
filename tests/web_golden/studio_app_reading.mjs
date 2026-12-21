// jsdom cases for the Recordings reading as one state machine: which recording is open,
// its audio, the re-analysis it follows and the address that names it, as the person switches
// rows, goes Back, opens Compare, re-analyzes and deletes, driven through the booted shell.
//
// Usage: node studio_app_reading.mjs <case>   (prints "OK" on success)

import { createRequire } from 'node:module';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert';

import { exitOnUnhandledRejection } from './app-shell.mjs';
import { jsonResponse } from './boot-fetch.mjs';
import { FULL_RESULT, RESULT, sessionPayload, summary } from './studio_app_fixture.mjs';
import {
  FakeServer,
  TWO,
  boot,
  deleteRow,
  drain,
  hidden,
  libRow,
  libraryPage,
  notices,
  openSessions,
  operationError,
  runCase,
  setHash,
} from './studio_app_harness.mjs';

exitOnUnhandledRejection();

const require = createRequire(import.meta.url);
const REPO_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');
const compareLogic = require(resolve(REPO_ROOT, 'web/app/studio/compare-logic.ts'));

// A promise the case resolves: `wait` is what a held answer awaits.
function gate() {
  let open;
  const wait = new Promise((r) => {
    open = r;
  });
  return { wait, open: () => open() };
}

// A server whose sessions in `audio` have their recording: GET answers has_audio true and HEAD
// …/audio answers what `heads[id]` returns (200 by default; it may await a gate first); a GET of
// the audio, which follows a failed probe, answers 500.
function withAudio(library, audio, heads = {}, results = {}) {
  const server = new FakeServer(library);
  server.handlers.push(async (method, path) => {
    const one = path.match(/^\/api\/v1\/sessions\/([^/]+)(\/audio)?$/);
    if (!one || !audio.includes(one[1])) return undefined;
    if (method === 'GET' && !one[2]) {
      return jsonResponse({
        ...sessionPayload(one[1]),
        has_audio: true,
        result: results[one[1]] ?? RESULT,
      });
    }
    if (method === 'HEAD' && one[2])
      return heads[one[1]] ? heads[one[1]]() : new Response(null, { status: 200 });
    // The error body a failed probe reads.
    if (method === 'GET' && one[2])
      return operationError(500, 'STORAGE_ERROR', 'The recording could not be read');
    return undefined;
  });
  return server;
}

// drain() plus the 16 ms frames readingAudio installs.
async function settle(window) {
  await drain();
  await new Promise((r) => window.setTimeout(r, 50));
  await drain();
}
function pressKey(window, code) {
  window.document.dispatchEvent(new window.KeyboardEvent('keydown', { code, bubbles: true }));
}
// The reading's audio element: the one the transport's Play starts.
async function readingAudio(window, doc, media) {
  // The shell runs frames as microtasks (app-shell.mjs), which a playing reading's frame loop would never leave.
  window.requestAnimationFrame = (cb) => window.setTimeout(() => cb(window.performance.now()), 16);
  const before = media.played.length;
  doc.getElementById('play-btn').click();
  await drain();
  assert.strictEqual(media.played.length, before + 1, "the reading's Play plays");
  const element = media.played.at(-1);
  doc.getElementById('play-btn').click();
  await drain();
  return element;
}
const transportTime = (doc) =>
  doc.querySelector('#studio-player .va-player__now')?.textContent ?? null;
const reanalyze = (doc) => doc.getElementById('reanalyze-btn');
const rerunPosts = (server, id) => server.count('POST', `/api/v1/sessions/${id}/jobs`);

// Hazard 26: with s1's audio attached, Compare (and before it, nothing else) takes the page;
// Space and ArrowRight act on no hidden reading.
async function keysBehindCompare() {
  const server = withAudio(TWO, ['s1', 's2']);
  const { window, doc, media } = await boot(server, {}, 'recordings/s1', { wide: true });
  await drain();
  assert.deepStrictEqual(openSessions(doc), ['s1']);
  const element = await readingAudio(window, doc, media);
  Object.defineProperty(element, 'duration', { configurable: true, value: 30 }); // jsdom's is NaN
  window.location.hash = compareLogic.compareArg('s2', 's1');
  await settle(window);
  assert.ok(doc.getElementById('studio-compare'), 'Compare is open');
  const plays = media.played.filter((e) => e === element).length;
  pressKey(window, 'Space');
  await settle(window);
  assert.strictEqual(
    media.played.filter((e) => e === element).length,
    plays,
    'Space plays no hidden reading'
  );
  pressKey(window, 'ArrowRight');
  await settle(window);
  assert.strictEqual(element.currentTime, 0, 'ArrowRight moves no hidden reading');
}

// Hazard b: B's audio failing leaves no audio attached, not A's; routing B again while its audio
// is still loading attaches B's once it answers.
async function previousAudioDetaches() {
  let headB = () => new Response(null, { status: 500 });
  const server = withAudio(TWO, ['s1', 's2'], { s2: () => headB() });
  const { window, doc, media } = await boot(server, {}, 'recordings/s1', { wide: true });
  await drain();
  await readingAudio(window, doc, media);
  window.location.hash = 'recordings/s2';
  await settle(window);
  assert.deepStrictEqual(openSessions(doc), ['s2']);
  assert.strictEqual(transportTime(doc), 'No audio', "B's failed audio leaves no audio attached");
  const plays = media.played.length;
  pressKey(window, 'Space');
  await settle(window);
  assert.strictEqual(media.played.length, plays, 'Space plays nothing');

  const held = gate();
  headB = async () => {
    await held.wait;
    return new Response(null, { status: 200 });
  };
  window.location.hash = 'recordings/s1';
  await settle(window);
  window.location.hash = 'recordings/s2';
  await settle(window);
  window.dispatchEvent(new window.HashChangeEvent('hashchange'));
  await settle(window);
  held.open();
  await settle(window);
  assert.notStrictEqual(transportTime(doc), 'No audio', "B's audio attaches once it answers");
  pressKey(window, 'Space');
  await settle(window);
  assert.strictEqual(media.played.length, plays + 1, 'Space plays B');
}

// Hazard k: re-analyzing s1 and then opening Compare from the rail leaves no "Re-analyzing" notice.
async function compareEndsTheRerunNotice() {
  const server = withAudio(TWO, ['s1', 's2']);
  server.handlers.push(async (method, path) =>
    method === 'POST' && path === '/api/v1/sessions/s1/jobs'
      ? jsonResponse({ job_id: 'n1' })
      : undefined
  );
  const { window, doc } = await boot(server, {}, 'recordings/s1', { wide: true });
  await drain();
  reanalyze(doc).click();
  await drain();
  assert.deepStrictEqual(
    notices(doc).map((n) => n[1]),
    ['Re-analyzing s1']
  );
  await setHash(window, compareLogic.compareArg('s2', 's1'));
  assert.ok(doc.getElementById('studio-compare'), 'Compare is open');
  assert.deepStrictEqual(
    notices(doc).filter((n) => /^Re-analyzing/.test(n[1])),
    [],
    'no Re-analyzing notice remains'
  );
}

// A recording's audio still loading when the person goes Back fails without an error over the library.
async function backBeforeAudioFails() {
  const held = gate();
  const server = withAudio(TWO, ['s1'], {
    s1: async () => {
      await held.wait;
      return new Response(null, { status: 500 });
    },
  });
  const { window, doc } = await boot(server, {}, 'recordings/s1');
  await drain();
  assert.deepStrictEqual(openSessions(doc), ['s1']);
  doc.querySelector('.va-header__back').click();
  await drain();
  held.open();
  await drain();
  assert.ok(libraryPage(doc), 'the library shows');
  assert.deepStrictEqual(notices(doc), [], 'with no error notice');
}

// Hazard e: with s1 open, a missing id and a failed load each show only their own state.
async function failedOpenHidesThePrevious() {
  const server = withAudio(TWO, ['s1']);
  server.handlers.push(async (method, path) => {
    if (method === 'GET' && path === '/api/v1/sessions/missing')
      return operationError(404, 'NOT_FOUND', 'Session not found');
    if (method === 'GET' && path === '/api/v1/sessions/s2')
      return operationError(500, 'DATABASE_ERROR', 'Database is locked');
    return undefined;
  });
  const { window, doc } = await boot(server, {}, 'recordings/s1');
  await drain();
  assert.deepStrictEqual(openSessions(doc), ['s1']);
  await setHash(window, 'recordings/missing');
  assert.ok(doc.querySelector('#dashboard-main .va-empty'), 'the Empty state shows');
  assert.ok(
    hidden(doc.getElementById('main-content')),
    "s1's reading is hidden under the Empty state"
  );

  await setHash(window, 'recordings/s1');
  assert.deepStrictEqual(openSessions(doc), ['s1']);
  await setHash(window, 'recordings/s2');
  assert.deepStrictEqual(
    notices(doc).map((n) => n[1]),
    ["Couldn't open s2"]
  );
  assert.ok(
    hidden(doc.getElementById('main-content')),
    "s1's reading is hidden under the error notice"
  );
}

// Hazard i: Re-analyze pressed twice while the first press waits starts one re-analysis; so does
// Compare's "Re-analyze … the same way".
async function oneRerunPerPress() {
  const server = withAudio(TWO, ['s1']);
  server.handlers.push(async (method, path) =>
    method === 'POST' && /^\/api\/v1\/sessions\/s[12]\/jobs$/.test(path)
      ? jsonResponse({ job_id: 'n1' })
      : undefined
  );
  const { window, doc } = await boot(server, {}, 'recordings/s1');
  await drain();
  reanalyze(doc).click();
  reanalyze(doc).click();
  await drain();
  assert.strictEqual(rerunPosts(server, 's1'), 1, 'two presses start one re-analysis');

  const reading = {
    ...FULL_RESULT,
    analysis: {
      ...FULL_RESULT.analysis,
      audio_info: { ...FULL_RESULT.analysis.audio_info, setup_fingerprint: 'a'.repeat(32) },
    },
    method_versions: { f0: '1', formant_dispersion: '1' },
  };
  const results = {
    s1: { ...reading, analysis_settings: { max_formant_hz: 4800 } },
    s2: {
      ...reading,
      provenance: {
        analysis_settings: { max_formant_hz: 5000 },
        method_versions: { 'formants.formant_dispersion_hz': '1' },
        input_sha256: null,
        stored_sha256: null,
        runtime: {
          kind: 'installed',
          package_version: '1.0.0',
          revision: null,
          revision_source: 'none',
        },
        profile: {
          key: 'feminine_reference',
          target_bands: {},
          target_directions: {},
          overrides: {},
        },
      },
    },
  };
  const compared = withAudio(TWO, ['s1', 's2'], {}, results);
  compared.handlers.push(async (method, path) =>
    method === 'POST' && /^\/api\/v1\/sessions\/s[12]\/jobs$/.test(path)
      ? jsonResponse({ job_id: 'n1' })
      : undefined
  );
  const other = await boot(compared, {}, compareLogic.compareArg('s1', 's2'));
  await drain();
  const resonance = other.doc.querySelector('#studio-compare [data-metric="resonance"]');
  assert.match(resonance.textContent, /Method changed/);
  assert.strictEqual(resonance.querySelector('.va-delta'), null);
  assert.strictEqual(resonance.querySelector('.bs-dot--older'), null);
  assert.ok(other.doc.querySelector('#studio-compare [data-metric="pitch"] .bs-dot--older'));
  const same = [...resonance.querySelectorAll('button')].find((b) =>
    / the same way$/.test(b.textContent)
  );
  assert.ok(same, 'Compare offers Re-analyze … the same way');
  same.click();
  same.click();
  await drain();
  assert.strictEqual(
    rerunPosts(compared, 's1'),
    1,
    "two presses of Compare's button start one re-analysis"
  );
}

// Hazard j: re-analyzing s1 and then opening an older entry: the re-analysis's end leaves a1 open.
async function openingAnotherStopsFollowing() {
  const server = withAudio(TWO, ['s1']);
  server.handlers.push(async (method, path) => {
    if (method === 'POST' && path === '/api/v1/sessions/s1/jobs')
      return jsonResponse({ job_id: 'n1' });
    if (method === 'GET' && path === '/api/v1/sessions/a1') {
      return jsonResponse({
        id: 'a1',
        label: null,
        filename: 'a1.wav',
        timestamp: '2026-04-10T10:00:00Z',
        has_audio: false,
        result: null,
      });
    }
    return undefined;
  });
  const { window, doc, sources } = await boot(server, {}, 'recordings/s1');
  await drain();
  reanalyze(doc).click();
  await drain();
  const stream = sources.at(-1);
  assert.strictEqual(stream.url, '/api/v1/jobs/n1/events');
  await setHash(window, 'recordings/a1');
  stream.emit('done', JSON.stringify({ job_id: 'n1' }));
  await drain();
  assert.strictEqual(
    window.location.hash,
    '#recordings/a1',
    "the re-analysis's end leaves a1 open"
  );
}

// Re-analyze waits for the recording's audio: disabled while it loads, enabled once it attaches,
// and disabled when it fails (STUDIO.md item 1, READING-STATES.md No audio).
async function reanalyzeWaitsForAudio() {
  const held = gate();
  let answer = 200;
  const server = withAudio(TWO, ['s1', 's2'], {
    s1: async () => {
      await held.wait;
      return new Response(null, { status: answer });
    },
  });
  const { window, doc } = await boot(server, {}, 'recordings/s1');
  await drain();
  assert.deepStrictEqual(openSessions(doc), ['s1']);
  assert.strictEqual(
    reanalyze(doc).getAttribute('aria-disabled'),
    'true',
    'disabled while the audio loads'
  );
  held.open();
  await drain();
  assert.notEqual(
    reanalyze(doc).getAttribute('aria-disabled'),
    'true',
    'enabled once the audio attaches'
  );

  answer = 500;
  await setHash(window, 'recordings/s2');
  await setHash(window, 'recordings/s1');
  assert.deepStrictEqual(openSessions(doc), ['s1']);
  assert.strictEqual(
    reanalyze(doc).getAttribute('aria-disabled'),
    'true',
    'disabled when the audio fails'
  );
}

// Hazard f: deleting s1 from the rail while it is re-analyzed closes its reading, and the
// re-analysis's end opens nothing.
async function deleteDuringRerun() {
  const server = withAudio(TWO, ['s1']);
  server.handlers.push(async (method, path) =>
    method === 'POST' && path === '/api/v1/sessions/s1/jobs'
      ? jsonResponse({ job_id: 'n1' })
      : undefined
  );
  const { window, doc, sources } = await boot(server, {}, 'recordings/s1', { wide: true });
  await drain();
  reanalyze(doc).click();
  await drain();
  const stream = sources.at(-1);
  deleteRow(doc, 's1');
  await drain();
  // From 1024 px the list then opens its latest recording (LIBRARY.md).
  assert.deepStrictEqual(openSessions(doc), ['s2'], "s1's reading closes");
  assert.strictEqual(window.location.hash, '#recordings/s2');
  stream.emit('done', JSON.stringify({ job_id: 'n1' }));
  await drain();
  assert.strictEqual(window.location.hash, '#recordings/s2', "the re-analysis's end opens nothing");
  assert.strictEqual(server.count('GET', '/api/v1/sessions/n1'), 0, 'nor loads its result');
}

// One file's upload opens at its own address when it finishes, marked in the library, and a
// reload at that address opens it.
async function singleUploadUrl() {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path) => {
    if (method === 'POST' && path === '/api/v1/jobs') return jsonResponse({ job_id: 'solo' });
    if (method === 'GET' && path === '/api/v1/jobs/solo') {
      return jsonResponse({ id: 'solo', status: 'done', filename: 'solo.wav', result: RESULT });
    }
    return undefined;
  });
  const { window, doc, sources } = await boot(server);
  const file = new window.File(['RIFF'], 'solo.wav', { type: 'audio/wav' });
  const drop = new window.Event('drop', { bubbles: true, cancelable: true });
  drop.dataTransfer = { files: [file] };
  doc.dispatchEvent(drop);
  await drain();
  server.library = { items: [summary('solo', '2026-06-03T10:00:00Z'), ...TWO.items] };
  sources.at(-1).emit('done', JSON.stringify({ job_id: 'solo' }));
  await drain();
  assert.strictEqual(
    window.location.hash,
    '#recordings/solo',
    'the finished upload is named in the URL'
  );
  assert.deepStrictEqual(openSessions(doc), ['solo']);
  assert.strictEqual(
    libRow(doc, 'solo').querySelector('.va-row__main').getAttribute('aria-current'),
    'page'
  );
  const reloaded = await boot(server, {}, 'recordings/solo');
  assert.deepStrictEqual(openSessions(reloaded.doc), ['solo'], 'a reload at that address opens it');
}

const CASES = {
  'keys-behind-compare': keysBehindCompare,
  'previous-audio-detaches': previousAudioDetaches,
  'compare-ends-the-rerun-notice': compareEndsTheRerunNotice,
  'back-before-audio-fails': backBeforeAudioFails,
  'failed-open-hides-the-previous': failedOpenHidesThePrevious,
  'one-rerun-per-press': oneRerunPerPress,
  'opening-another-stops-following': openingAnotherStopsFollowing,
  'reanalyze-waits-for-audio': reanalyzeWaitsForAudio,
  'delete-during-rerun': deleteDuringRerun,
  'single-upload-url': singleUploadUrl,
};

runCase(CASES, process.argv[2]);
