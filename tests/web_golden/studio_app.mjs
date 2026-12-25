// jsdom harness for the Studio surface's app.ts wiring: the library page, the
// single-session reading, the A/B compare view, and the shell around them (routes, uploads and job events,
// Whisper defaults, the live-take handoff), driven
// through the booted shell the way a user drives them (row clicks, hash
// routes, form input, confirm dialogs) against a controllable fetch.
//
// Usage: node studio_app.mjs <case>   (prints "OK" on success)
// Each case boots a fresh shell and self-asserts; see CASES at the bottom.
// Uploading several files at once is in studio_app_upload.mjs.
// Deleting behind the undo bar is in studio_app_delete.mjs.
// Retrying a failed analysis is in studio_app_retry.mjs.
// Following a job, its failure, the reading's states and the runtime question are in studio_app_states.mjs.
// The library's own states (empty, loading, search, weeks, rows) are in studio_library_states.mjs.

import assert from 'node:assert';

import { exitOnUnhandledRejection } from './app-shell.mjs';
import { jsonResponse } from './boot-fetch.mjs';
import { FULL_RESULT, RESULT, sessionPayload, summary } from './studio_app_fixture.mjs';
import {
  FakeServer,
  TWO,
  boot,
  drain,
  libRow,
  openSessions,
  runCase,
  setHash,
  notices,
  chooseFile,
  hidden,
  libraryPage,
} from './studio_app_harness.mjs';

import {
  compareFromLibraryThenDeleteHalf,
  compareReadingPassages,
  compareRouteAway,
  loadGenerations,
} from './studio_app_compare.mjs';

exitOnUnhandledRejection();

// A row click opens that session in the detail pane and marks it active;
// closing the pane clears the mark.
async function selectAndClose() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  assert.ok(libRow(doc, 's1'), 'the library renders inside the booted Studio shell');

  libRow(doc, 's1').querySelector('.va-row__main').click();
  await drain();
  assert.strictEqual(window.location.hash, '#recordings/s1', 'a row click routes to the session');
  assert.strictEqual(server.count('GET', '/api/v1/sessions/s1'), 1, 'the session is fetched');
  assert.deepStrictEqual(openSessions(doc), ['s1'], 'the reading shows the loaded session');

  doc.querySelector('.va-header__back').click();
  await drain();
  assert.deepStrictEqual(openSessions(doc), [], 'closing the reading returns to the library');
  assert.strictEqual(window.location.hash, '#recordings', 'closing drops the session deep link');
}

// ── app.ts shell wiring ─────────────────────────────────────────────────────

// #recordings alone shows the library default state; a session loads only when
// the route names one. Closing a session drops
// the deep link without adding a history entry.
async function routes() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  assert.strictEqual(
    server.count('GET', '/api/v1/sessions/s1') + server.count('GET', '/api/v1/sessions/s2'),
    0,
    '#recordings alone loads no session'
  );
  assert.ok(libraryPage(doc), '#recordings shows the library page');

  await setHash(window, 'recordings/s1');
  assert.strictEqual(server.count('GET', '/api/v1/sessions/s1'), 1);
  assert.ok(!hidden(doc.getElementById('main-content')), 'the session renders');
  const entries = window.history.length;
  doc.querySelector('.va-header__back').click();
  await drain();
  assert.strictEqual(window.location.hash, '#recordings');
  assert.strictEqual(window.history.length, entries, 'closing adds no history entry');
  assert.ok(hidden(doc.getElementById('main-content')), 'closing hides the session');
  assert.ok(libraryPage(doc), 'closing shows the library page');
}

// A session added on another surface in this tab (a backup restore in
// Settings) shows in the library on returning to Studio. Moving between sessions
// inside Studio does not reload the list.
async function libraryReloadsOnReturn() {
  const server = new FakeServer({ items: [summary('s2', '2026-06-01T10:00:00Z')] });
  const { window, doc } = await boot(server);
  assert.ok(libRow(doc, 's2'));
  assert.ok(!libRow(doc, 's1'));

  await setHash(window, 'settings');
  server.library = TWO;
  await setHash(window, 'recordings');
  assert.ok(libRow(doc, 's1'), 'the imported session shows on returning to Studio');

  const lists = server.count('GET', '/api/v1/sessions');
  libRow(doc, 's1').querySelector('.va-row__main').click();
  await drain();
  assert.strictEqual(window.location.hash, '#recordings/s1');
  assert.strictEqual(
    server.count('GET', '/api/v1/sessions'),
    lists,
    'opening a session keeps the loaded list'
  );
}

// Enter on the row whose reading is open skips the rest of the list.
async function enterOnTheOpenRowGoesToItsReading() {
  const { doc } = await boot(new FakeServer(TWO));
  const row = () => libRow(doc, 's1').querySelector('.va-row__main');
  row().click();
  await drain();
  row().focus();
  row().click();
  await drain();
  assert.strictEqual(doc.activeElement.id, 'reading-name', 'the open row moves on to its reading');
}

// A reload that finds the same sessions keeps the rows, so the row the reader focused
// keeps focus.
async function libraryKeepsFocusOnSameList() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  libRow(doc, 's1').querySelector('.va-row__main').focus();

  const lists = server.count('GET', '/api/v1/sessions');
  await setHash(window, 'settings');
  await setHash(window, 'recordings');
  assert.ok(
    server.count('GET', '/api/v1/sessions') > lists,
    'returning to Studio reloads the library'
  );
  assert.strictEqual(
    doc.activeElement?.closest('.va-row')?.getAttribute('data-session-id'),
    's1',
    'the focused row keeps focus'
  );
}

// Back from #recordings/<id> to #recordings closes the report, as the Close button does. An upload
// while a report is open closes it and follows the new job.
async function backClosesReport() {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path) => {
    if (method === 'POST' && path === '/api/v1/jobs') return jsonResponse({ job_id: 'up1' });
    return undefined;
  });
  const { window, doc, sources } = await boot(server);
  libRow(doc, 's1').querySelector('.va-row__main').click();
  await drain();
  assert.ok(!hidden(doc.getElementById('main-content')), 'the row opens its report');

  window.history.back();
  await drain();
  assert.strictEqual(window.location.hash, '#recordings');
  assert.ok(hidden(doc.getElementById('main-content')), 'Back hides the report');
  assert.ok(libraryPage(doc), 'Back shows the library page');
  assert.deepStrictEqual(openSessions(doc), [], 'Back closes the reading');

  await setHash(window, 'recordings/s2');
  assert.deepStrictEqual(openSessions(doc), ['s2'], 'a session opens again after Back');
  chooseFile(window, doc.getElementById('file-input'), 'take.wav');
  await drain();
  assert.strictEqual(
    window.location.hash,
    '#recordings',
    "the upload drops the open session's link"
  );
  assert.deepStrictEqual(openSessions(doc), [], 'the upload closes the open session');
  assert.deepStrictEqual(
    sources.map((s) => s.url),
    ['/api/v1/jobs/up1/events'],
    "the upload's job is followed"
  );
  assert.deepStrictEqual(
    notices(doc),
    [['progress', 'Analyzing take', 'Waiting for the analyzer to start…', []]],
    'the upload is followed in a progress notice'
  );
}

// A report leads with the reading: the recording's name and date, the headline about each banded
// metric and the hero scales. Its All measurements button opens the page of every family in the
// reading's place, Resonance led by formant dispersion. The library row of the open recording is
// marked current, for the desktop rail.
async function reportHierarchy() {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path) =>
    method === 'GET' && path === '/api/v1/sessions/s1'
      ? jsonResponse({
          ...sessionPayload('s1'),
          label: 'Harbour reading',
          timestamp: '2026-10-15T09:30:00Z',
          duration_seconds: 24,
          result: {
            ...FULL_RESULT,
            metrics: [
              ...FULL_RESULT.metrics,
              {
                key: 'resonance_scale',
                label: 'Resonance scale',
                category: 'secondary',
                family: 'Resonance',
                is_family_default: false,
                tooltip: 'How bright or dark your voice sounds.',
                unit: '',
                value: 1.05,
                formatted_value: '1.05× (+5.0%)',
                extras: {},
              },
            ],
            targets: {
              pitch: { low: 165, high: 255 },
              resonance: { low: 1175, high: 1300 },
              expressiveness: { low: 3.0, high: 6.0 },
            },
            near_margins: { pitch: 1, resonance: 1, expressiveness: 0.5 },
          },
        })
      : undefined
  );
  const { window, doc } = await boot(server, {}, 'recordings/s1');
  const top = doc.getElementById('studio-top');
  assert.strictEqual(top.querySelector('h1').textContent, 'Harbour reading Oct 15 0:24');
  // 182.4 Hz is inside 165–255 Hz; 1078 Hz is 97 Hz under 1175 Hz, past the 1-semitone margin.
  assert.strictEqual(
    top.querySelector('.va-reading__headline').textContent,
    'Your pitch sat inside your band; your resonance sat 97 Hz under your band.'
  );
  assert.deepStrictEqual(
    Array.from(
      top.querySelectorAll('.va-band-scale[data-size="hero"] .bs-label'),
      (n) => n.textContent
    ),
    ['Pitch', 'Resonance', 'Expressiveness']
  );

  const page = doc.getElementById('studio-measurements');
  assert.ok(page.hidden, 'All measurements starts closed');
  Array.from(top.querySelectorAll('button'))
    .find((b) => b.textContent === 'All measurements')
    .click();
  assert.ok(!page.hidden, 'the button opens All measurements');
  assert.ok(
    doc.getElementById('dashboard').hasAttribute('data-measurements'),
    "the page takes the reading's place"
  );
  const resonance = page.querySelector('[data-family="Resonance"]');
  assert.strictEqual(
    resonance.querySelector('.va-measures__scale').dataset.metric,
    'formant_dispersion',
    'Resonance leads with formant dispersion'
  );
  assert.deepStrictEqual(
    Array.from(resonance.querySelectorAll('.va-measure'), (row) => [
      row.dataset.metric,
      row.querySelector('.va-measure__value').textContent,
    ]),
    [['resonance_scale', '1.05× (+5.0%)']],
    'the rest of Resonance follows as rows'
  );

  const current = Array.from(doc.querySelectorAll('.va-row__main[aria-current="page"]'), (n) =>
    n.closest('[data-session-id]').getAttribute('data-session-id')
  );
  assert.deepStrictEqual(current, ['s1'], "the open recording's row is current");
}

// A page opened at #recordings/<id> loads that session once.
async function deepLinkBoot() {
  const server = new FakeServer(TWO);
  const { doc } = await boot(server, {}, 'recordings/s1');
  assert.strictEqual(server.count('GET', '/api/v1/sessions/s1'), 1);
  assert.strictEqual(doc.getElementById('reading-name').textContent, 's1');
  assert.deepStrictEqual(openSessions(doc), ['s1']);
}

// A load that resolves after the user closed the session does not paint.
async function closeCancelsPendingLoad() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  server.hold('s1');
  await setHash(window, 'recordings/s1');
  await setHash(window, 'recordings');
  server.release('s1');
  await drain();
  assert.strictEqual(window.location.hash, '#recordings');
  assert.ok(hidden(doc.getElementById('main-content')), 'the late session stays hidden');
  assert.notStrictEqual(doc.getElementById('reading-name')?.textContent, 's1');
  assert.deepStrictEqual(openSessions(doc), []);
}

// The transcript rows render with a banded result (a phrase's share inside the band, the word
// that sat outside it in bold, a wordless stretch as its own row) and clear on close.
async function transcriptRows() {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path) => {
    if (method !== 'GET' || path !== '/api/v1/sessions/s1') return undefined;
    return jsonResponse({
      ...sessionPayload('s1'),
      result: {
        ...RESULT,
        timeline: {
          ...RESULT.timeline,
          pitch_contour: [
            [0, 200],
            [0.1, 200],
            [0.2, 150],
            [0.3, 140],
            [2, 200],
            [2.1, 210],
          ],
        },
        targets: { pitch: { low: 165, high: 255 } },
        transcript: {
          full_text: 'Hello moon',
          model_name: 'small',
          vowel_formants: [],
          segments: [
            { text: 'Hello', start: 0, end: 0.15 },
            { text: 'moon', start: 0.2, end: 0.3 },
          ],
          non_speech_spans: [{ start: 1.5, end: 2.2 }],
        },
      },
    });
  });
  const { window, doc } = await boot(server);
  await setHash(window, 'recordings/s1');
  const card = doc.getElementById('transcript-card');
  assert.strictEqual(card.hidden, false, 'the transcript renders for a result with words');
  assert.strictEqual(
    card.querySelector('.va-caption').textContent,
    '1 phrase, plus 1 part with no words. Bold words sat mostly outside your band. Click a word to play from it or correct it.'
  );
  const rows = [...card.querySelectorAll('.va-trow')];
  assert.deepStrictEqual(
    rows.map((row) => [row.dataset.kind, row.querySelector('.va-trow__time').textContent]),
    [
      ['phrase', '0:00'],
      ['no-words', '0:02'],
    ]
  );
  assert.strictEqual(rows[0].querySelector('.va-trow__pct').textContent, '50% inside');
  assert.deepStrictEqual(
    [...rows[0].querySelectorAll('.va-trow__word.is-outside')].map((w) => w.textContent),
    ['moon']
  );
  assert.strictEqual(rows[1].querySelector('.va-trow__words').textContent, 'No words');
  doc.querySelector('.va-header__back').click();
  await drain();
  assert.ok(card.hidden && card.childElementCount === 0, 'closing clears the transcript');
}

// A live take's socket opens on the page's own origin.
async function liveSocketOrigin() {
  const { window, sockets } = await boot(new FakeServer(TWO));
  window.vaTestModules.application.startLive(
    { schema_version: 'realtime-config-v1', model: 'small' },
    () => {}
  );
  assert.deepStrictEqual(
    sockets.map((s) => s.url),
    ['ws://localhost/api/v1/realtime/ws']
  );
}

const CASES = {
  'library-reloads-on-return': libraryReloadsOnReturn,
  'select-and-close': selectAndClose,
  'compare-from-library-then-delete-half': compareFromLibraryThenDeleteHalf,
  'compare-reading-passages': compareReadingPassages,
  'compare-route-away': compareRouteAway,
  'load-generations': loadGenerations,
  routes: routes,
  'enter-on-the-open-row-goes-to-its-reading': enterOnTheOpenRowGoesToItsReading,
  'library-keeps-focus-on-same-list': libraryKeepsFocusOnSameList,
  'back-closes-report': backClosesReport,
  'deep-link-boot': deepLinkBoot,
  'report-hierarchy': reportHierarchy,
  'close-cancels-pending-load': closeCancelsPendingLoad,
  'transcript-rows': transcriptRows,
  'live-socket-origin': liveSocketOrigin,
};

runCase(CASES, process.argv[2]);
